"""Acquire an entire feeder stack using the Windows Scan runtime."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading

from PIL import Image

_capture_lock = threading.Lock()
_max_pixels = 24_000_000
_formats = {"PNG", "JPEG", "BMP", "TIFF"}
_monochrome = [0] * 128 + [255] * 128

# Do not interpolate a selected device ID or filepath into the PowerShell code.
_winrt = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$scannerType = [Windows.Devices.Scanners.ImageScanner, Windows.Devices.Scanners, ContentType=WindowsRuntime]
$methods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Length -eq 1
}
function Wait-Operation($operation, [type]$resultType, [switch]$withProgress) {
    if ($withProgress) {
        $method = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperationWithProgress`2' }
        $task = $method.MakeGenericMethod($resultType, [uint32]).Invoke($null, @($operation))
    } else {
        $method = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' }
        $task = $method.MakeGenericMethod($resultType).Invoke($null, @($operation))
    }
    return ,($task.GetAwaiter().GetResult())
}
function Write-Result($result) {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    [Console]::WriteLine((ConvertTo-Json -InputObject $result -Compress))
}
function Get-Scanners {
    $deviceType = [Windows.Devices.Enumeration.DeviceInformation, Windows.Devices.Enumeration, ContentType=WindowsRuntime]
    $collectionType = [Windows.Devices.Enumeration.DeviceInformationCollection, Windows.Devices.Enumeration, ContentType=WindowsRuntime]
    return ,(Wait-Operation ($deviceType::FindAllAsync($scannerType::GetDeviceSelector())) $collectionType)
}
"""

_list_command = _winrt + """
$devices = Get-Scanners
$result = @(foreach ($device in $devices) { @{id=$device.Id; name=$device.Name} })
Write-Result $result
"""

_scan_command = _winrt + """
try {
    $devices = Get-Scanners
    if (-not (@($devices | Where-Object { $_.Id -ceq $env:OMR_SCAN_DEVICE }).Count)) { exit 3 }
    $device = Wait-Operation ($scannerType::FromIdAsync($env:OMR_SCAN_DEVICE)) $scannerType
    if ($null -eq $device) { exit 3 }
    $source = [Windows.Devices.Scanners.ImageScannerScanSource, Windows.Devices.Scanners, ContentType=WindowsRuntime]::Feeder
    if (-not $device.IsScanSourceSupported($source)) { exit 4 }
    $config = $device.FeederConfiguration
    $config.MaxNumberOfPages = 0  # WIA ALL_PAGES: scan until the feeder is empty.
    if ($config.CanScanDuplex) { $config.Duplex = $false }
    $resolutionType = [Windows.Devices.Scanners.ImageScannerResolution, Windows.Devices.Scanners, ContentType=WindowsRuntime]
    $resolution = [Activator]::CreateInstance($resolutionType)
    $resolution.DpiX = 300
    $resolution.DpiY = 300
    $config.DesiredResolution = $resolution
    $gray = [Windows.Devices.Scanners.ImageScannerColorMode, Windows.Devices.Scanners, ContentType=WindowsRuntime]::Grayscale
    if ($config.IsColorModeSupported($gray)) { $config.ColorMode = $gray }
    $crop = [Windows.Devices.Scanners.ImageScannerAutoCroppingMode, Windows.Devices.Scanners, ContentType=WindowsRuntime]::Disabled
    if ($config.IsAutoCroppingModeSupported($crop)) { $config.AutoCroppingMode = $crop }
    $format = [Windows.Devices.Scanners.ImageScannerFormat, Windows.Devices.Scanners, ContentType=WindowsRuntime]
    $supported = $false
    foreach ($candidate in @($format::Png, $format::Tiff, $format::Jpeg, $format::DeviceIndependentBitmap)) {
        if ($config.IsFormatSupported($candidate)) {
            $config.Format = $candidate
            $supported = $true
            break
        }
    }
    if (-not $supported) { exit 5 }
    $folderType = [Windows.Storage.StorageFolder, Windows.Storage, ContentType=WindowsRuntime]
    $resultType = [Windows.Devices.Scanners.ImageScannerScanResult, Windows.Devices.Scanners, ContentType=WindowsRuntime]
    $folder = Wait-Operation ($folderType::GetFolderFromPathAsync($env:OMR_SCAN_FOLDER)) $folderType
    $result = Wait-Operation ($device.ScanFilesToFolderAsync($source, $folder)) $resultType -withProgress
    Write-Result @(foreach ($file in $result.ScannedFiles) { $file.Name })
} catch {
    for ($cause = $_.Exception; $null -ne $cause; $cause = $cause.InnerException) {
        switch ($cause.HResult) {
            -2145320958 { exit 6 }  # WIA_ERROR_PAPER_JAM (0x80210002)
            -2145320957 { exit 7 }  # WIA_ERROR_PAPER_EMPTY (0x80210003)
            -2145320954 { exit 8 }  # WIA_ERROR_BUSY (0x80210006)
        }
    }
    exit 1
}
"""


class ScannerError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _run(command: str, timeout: int, **environment: str) -> list:
    if os.name != "nt":
        raise ScannerError(501, "Feeder scanning requires the local Windows app.")
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-STA", "-Command", command],
            env={**os.environ, **environment},
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise ScannerError(504, "Windows scanning timed out. No sheets were added.") from error
    except OSError as error:
        raise ScannerError(503, "Windows scanner capture is unavailable. Use Upload Sheets instead.") from error
    if result.returncode:
        status, message = {
            3: (404, "The selected Windows scanner is no longer available. Refresh the scanner list."),
            4: (422, "This scanner does not expose a document feeder to Windows. Install its scan driver or use Upload Sheets."),
            5: (422, "The feeder does not support a compatible image format. Use Upload Sheets."),
            6: (409, "Paper jam. No sheets were added. Clear the jam and reload the full stack before retrying."),
            7: (422, "The feeder did not return a batch. Load the full stack and try again."),
            8: (409, "The scanner is busy. Close other scanning apps and try again."),
        }.get(result.returncode, (502, "Windows could not complete the scanner request. No sheets were added."))
        raise ScannerError(status, message)
    try:
        data = json.loads(result.stdout)
        if isinstance(data, list):
            return data
    except (ValueError, UnicodeError):
        pass
    raise ScannerError(502, "Windows did not return a valid scanner response.")


def list_scanners() -> list[dict[str, str]]:
    devices = _run(_list_command, 20)
    return [entry for entry in devices if isinstance(entry, dict)
            and all(isinstance(entry.get(key), str) and entry[key] for key in ("id", "name"))]


def _encode_capture(path: Path, folder: Path, start: int, black_and_white: bool) -> list[Path]:
    try:
        if not path.stat().st_size:
            raise ScannerError(422, "A captured file is empty. No sheets were added.")
        pages = []
        with Image.open(path) as image:
            if image.format not in _formats:
                raise ScannerError(422, "The feeder returned an unsupported image format. No sheets were added.")
            for frame in range(getattr(image, "n_frames", 1)):
                image.seek(frame)
                if image.width * image.height > _max_pixels:
                    raise ScannerError(422, "A captured page is too large. No sheets were added.")
                page = image.convert("L")
                if black_and_white:
                    page = page.point(_monochrome, mode="1")
                dest = folder / f"{start + frame:04d}.png"
                page.save(dest, format="PNG", optimize=True)
                pages.append(dest)
        return pages
    except (OSError, EOFError, ValueError, Image.DecompressionBombError) as error:
        raise ScannerError(422, "Windows returned a scan that could not be saved. No sheets were added.") from error


def capture_feeder(device_id: str, directory: Path, black_and_white: bool = False) -> list[Path]:
    if not _capture_lock.acquire(blocking=False):
        raise ScannerError(409, "A feeder scan is already running. Wait for it to finish.")
    try:
        with tempfile.TemporaryDirectory(prefix="raw-", dir=directory) as raw:
            source = Path(raw)
            files = _run(_scan_command, 600, OMR_SCAN_DEVICE=device_id, OMR_SCAN_FOLDER=raw)
            if not files:
                raise ScannerError(422, "The feeder returned no pages. Load the stack and try again.")
            pages = []
            seen = set()
            for name in files:
                if (not isinstance(name, str) or Path(name).name != name or ":" in name or name in (".", "..")
                        or name.casefold() in seen):
                    raise ScannerError(502, "Windows returned an invalid scan batch. No sheets were added.")
                seen.add(name.casefold())
                pages.extend(_encode_capture(source / name, directory, len(pages) + 1, black_and_white))
            return pages
    finally:
        _capture_lock.release()
