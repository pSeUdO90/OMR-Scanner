using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Web.Script.Serialization;

class Setup : Form {
#if UPDATE
    new static readonly bool Update = true;
#else
    new static readonly bool Update = false;
#endif
    TextBox program = new TextBox(), data = new TextBox(), confirmation = new TextBox();
    RadioButton keep = new RadioButton(), fresh = new RadioButton();
    CheckBox lanHost = new CheckBox(), start = new CheckBox();
    Button install = new Button();
    Label status = new Label();
    ProgressBar progressBar = new ProgressBar();
    static readonly Color Ink = Color.FromArgb(22, 38, 51);
    static readonly Color Muted = Color.FromArgb(74, 92, 104);
    static readonly Color Accent = Color.FromArgb(0, 98, 102);
    static readonly string[] Steps = {
        "Unpacking installation files", "Checking the package and destination",
        "Staging program files", "Preparing the data folder", "Applying the software",
        "Verifying the installation", "Finishing setup"
    };
    bool busy;

    public Setup() {
        Text = "GV OMR App - Designed by SID" + (Update ? " - Update" : " - Setup");
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(680, Update ? 545 : 605);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        Font = new Font("Segoe UI", 10);
        BackColor = Color.White;
        ForeColor = Ink;
        var banner = new Panel { BackColor = Color.FromArgb(232, 247, 246), Bounds = new Rectangle(0, 0, 680, 113) };
        banner.Controls.Add(new Label {
            Text = Update ? "Update GV OMR" : "Set up GV OMR",
            Font = new Font("Segoe UI", 21, FontStyle.Bold), Bounds = new Rectangle(23, 18, 630, 45), ForeColor = Ink
        });
        banner.Controls.Add(new Label {
            Text = Update ? "Refresh the Windows app without replacing your records." : "Windows app  •  Designed by SID",
            Bounds = new Rectangle(25, 69, 630, 30), ForeColor = Muted
        });
        Controls.Add(banner);
        AddLabel("Software folder", 25, 122, 560, 25);
        program.SetBounds(25, 150, 550, 28);
        program.Text = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "OMR Software");
        Controls.Add(program);
        Browse(program, 585, 150);
        AddLabel("Data folder — database, scans and results", 25, 193, 620, 25);
        data.SetBounds(25, 222, 550, 28);
        Controls.Add(data);
        Browse(data, 585, 222);
        data.Text = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OMR Data");

        keep.Text = "Keep existing data (recommended)";
        keep.SetBounds(25, 270, 620, 30);
        keep.Checked = true;
        Controls.Add(keep);
        fresh.Text = "Create a fresh database — remove ALL active OMR records";
        fresh.SetBounds(25, 303, 630, 30);
        Controls.Add(fresh);
        var modeHint = AddLabel("Fresh mode archives old OMR databases, scans and results first. Licence files remain.", 25, 338, 630, 40);
        confirmation.SetBounds(25, 381, 270, 28);
        confirmation.Enabled = false;
        Controls.Add(confirmation);
        var confirmationHint = AddLabel("For fresh mode, type NEW to confirm.", 305, 383, 340, 28);
        fresh.CheckedChanged += delegate { confirmation.Enabled = fresh.Checked; };
        if (!Update) {
            lanHost.Text = "Enable LAN hosting on this computer (main PC only)";
            lanHost.SetBounds(25, 419, 630, 28);
            Controls.Add(lanHost);
            AddLabel("Other PCs on the same Private network open the address shown by OMR.", 43, 448, 600, 25).ForeColor = Muted;
        }

        int extra = Update ? 0 : 60;
        start.Text = "Start OMR when finished";
        start.SetBounds(25, 424 + extra, 390, 28);
        start.Checked = Update || File.Exists(Path.Combine(program.Text, "MAC.md"));
        Controls.Add(start);
        install.Text = Update ? "Update OMR" : "Install OMR";
        install.SetBounds(478, 424 + extra, 175, 38);
        install.FlatStyle = FlatStyle.Flat;
        install.FlatAppearance.BorderSize = 0;
        install.BackColor = Accent;
        install.ForeColor = Color.White;
        Controls.Add(install);
        status.SetBounds(25, 470 + extra, 630, 30);
        status.ForeColor = Muted;
        status.Text = "Windows 10/11, 64-bit • Offline installation";
        Controls.Add(status);
        progressBar.SetBounds(25, 502 + extra, 630, 20);
        progressBar.Maximum = Steps.Length;
        progressBar.Visible = false;
        Controls.Add(progressBar);
        if (Update) {
            fresh.Visible = false;
            confirmation.Visible = false;
            keep.Enabled = false;
            modeHint.Text = "Your database, scans, results, and licence settings stay in place.";
            confirmationHint.Visible = false;
            data.ReadOnly = true;
        }
        program.Leave += delegate { ReadPointer(); };
        install.Click += async delegate { await InstallClicked(); };
        FormClosing += delegate(object sender, FormClosingEventArgs e) { if (busy) e.Cancel = true; };
        ReadPointer();
    }

    Label AddLabel(string text, int x, int y, int width, int height) {
        var label = new Label { Text = text, Bounds = new Rectangle(x, y, width, height) };
        Controls.Add(label);
        return label;
    }

    void Browse(TextBox box, int x, int y) {
        var button = new Button { Text = "Browse…", Bounds = new Rectangle(x, y, 70, 29) };
        if (Update && box == data) button.Enabled = false;
        button.Click += delegate {
            using (var dialog = new FolderBrowserDialog()) {
                dialog.Description = box == data ? "Select a dedicated OMR data folder" : "Select the OMR software folder";
                dialog.SelectedPath = box.Text;
                if (dialog.ShowDialog(this) == DialogResult.OK) {
                    box.Text = dialog.SelectedPath;
                    if (box == program) ReadPointer();
                }
            }
        };
        Controls.Add(button);
    }

    void ReadPointer() {
        string folder = program.Text.Trim();
        if (!Update) {
            bool existing = File.Exists(Path.Combine(folder, "Start OMR LAN.bat"));
            if (existing || !lanHost.Enabled) lanHost.Checked = existing;
            lanHost.Enabled = !existing;
        }
        string path = Path.Combine(folder, "OMR Data Path.txt");
        if (File.Exists(path)) {
            string saved = File.ReadAllText(path).Trim().Trim('"');
            data.Text = Path.GetFullPath(Path.IsPathRooted(saved) ? saved : Path.Combine(folder, saved));
        }
    }

    void ShowStep(int step) {
        if (!busy || step < 1 || step > Steps.Length || step - 1 < progressBar.Value) return;
        progressBar.Visible = true;
        progressBar.Style = step == 1 ? ProgressBarStyle.Marquee : ProgressBarStyle.Continuous;
        progressBar.Value = step - 1;
        status.Text = String.Format("Step {0} of {1}: {2}…", step, Steps.Length, Steps[step - 1]);
    }

    async Task InstallClicked() {
        string appPath = program.Text.Trim(), dataPath = data.Text.Trim();
        if (!Path.IsPathRooted(appPath) || !Path.IsPathRooted(dataPath)) { MessageBox.Show(this, "Select full software and data folder paths."); return; }
        if (!Update && keep.Checked && !File.Exists(Path.Combine(dataPath, "database", "omr.db"))) {
            MessageBox.Show(this, "Select an existing OMR data folder or choose Create a fresh database."); return;
        }
        if (fresh.Checked && confirmation.Text.Trim() != "NEW") {
            MessageBox.Show(this, "Type NEW to confirm a completely fresh database. Old records will be archived."); return;
        }
        if (fresh.Checked && MessageBox.Show(this,
                "Create a completely NEW database at:\n" + dataPath + "\n\nOld OMR accounts, exams, students and results in this folder will be archived. Licence files remain.\n\nContinue?",
                "Confirm fresh database", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
        bool createFresh = fresh.Checked, enableLan = !Update && lanHost.Checked;
        busy = true;
        install.Enabled = program.Enabled = data.Enabled = lanHost.Enabled = false;
        progressBar.Value = 0;
        ShowStep(1);
        IProgress<int> progress = new Progress<int>(ShowStep);
        try {
            var result = await Task.Run(() => Run(appPath, dataPath, createFresh, false, null, enableLan, progress));
            if (!(bool)result["ok"]) throw new Exception(Convert.ToString(result["error"]));
            progressBar.Style = ProgressBarStyle.Continuous;
            progressBar.Value = Steps.Length;
            status.Text = "Installation complete";
            string message = "OMR " + result["version"] + " is ready.\n\nSoftware: " + appPath + "\nData: " + dataPath;
            object login;
            if (result.TryGetValue("first_login_file", out login) && login != null) {
                message += "\n\nYour new administrator login is saved in:\n" + login;
                Process.Start("notepad.exe", Quote(Convert.ToString(login)));
            } else message += "\n\nUse your existing accounts and passwords.";
            object lan;
            if (result.TryGetValue("lan_host", out lan) && (bool)lan)
                message += "\n\nLAN hosting is enabled. Other PCs use the address shown by OMR.";
            object pending;
            if (result.TryGetValue("software_cleanup_pending", out pending))
                message += "\n\nWindows is still using the temporary folder. Close other OMR processes and remove:\n" + pending;
            if (start.Checked) Process.Start(Path.Combine(appPath, "OMR.exe"));
            busy = false;
            MessageBox.Show(this, message, "OMR installation complete", MessageBoxButtons.OK, MessageBoxIcon.Information);
            Close();
        } catch (Exception error) {
            busy = false;
            install.Enabled = program.Enabled = data.Enabled = true;
            lanHost.Enabled = !Update && !File.Exists(Path.Combine(appPath, "Start OMR LAN.bat"));
            progressBar.Value = 0;
            progressBar.Visible = false;
            status.Text = "Installation did not complete.";
            MessageBox.Show(this, error.Message, "OMR setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    static string Quote(string value) { return "\"" + value.Replace("\"", "\\\"").TrimEnd('\\') + "\""; }

    static void Extract(string archive, string folder) {
        Directory.CreateDirectory(folder);
        string prefix = Path.GetFullPath(folder) + Path.DirectorySeparatorChar;
        using (ZipArchive zip = ZipFile.OpenRead(archive)) foreach (ZipArchiveEntry entry in zip.Entries) {
            string path = Path.GetFullPath(Path.Combine(folder, entry.FullName));
            if (!path.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) || entry.FullName.Contains(":"))
                throw new Exception("Invalid installer archive path");
            if (entry.FullName.EndsWith("/")) Directory.CreateDirectory(path);
            else {
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                entry.ExtractToFile(path, true);
            }
        }
    }

    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    static extern void SHChangeNotify(uint eventId, uint flags, string item, IntPtr other);

    static void Shortcuts(string program, bool existingOnly) {
        Type type = Type.GetTypeFromProgID("WScript.Shell");
        dynamic shell = Activator.CreateInstance(type);
        string executable = Path.GetFullPath(Path.Combine(program, "OMR.exe"));
        foreach (string folder in new string[] {
            Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "OMR Software")
        }) {
            string path = Path.Combine(folder, "GV OMR App - Designed by SID.lnk");
            if (existingOnly && !File.Exists(path)) continue;
            if (!existingOnly) Directory.CreateDirectory(folder);
            dynamic link = shell.CreateShortcut(path);
            if (existingOnly && !String.Equals(Path.GetFullPath((string)link.TargetPath), executable, StringComparison.OrdinalIgnoreCase)) continue;
            link.TargetPath = executable;
            link.WorkingDirectory = program;
            link.Description = "GV OMR App - Designed by SID";
            link.IconLocation = Path.Combine(program, "assets", "app-icon.ico") + ",0";
            link.Save();
            SHChangeNotify(0x00002000, 0x0005, path, IntPtr.Zero);
        }
    }

    static Dictionary<string, object> Run(string program, string data, bool fresh, bool noShortcuts,
                                           string resultPath, bool lan, IProgress<int> progress = null) {
        if (!Environment.Is64BitOperatingSystem) throw new Exception("OMR requires 64-bit Windows 10 or 11.");
        string temp = Path.Combine(Path.GetTempPath(), "OMR-Setup-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(temp);
        try {
            if (progress != null) progress.Report(1);
            string zip = Path.Combine(temp, "program.zip"), source = Path.Combine(temp, "payload"), result = Path.Combine(temp, "result.json");
            using (Stream input = Assembly.GetExecutingAssembly().GetManifestResourceStream("program.zip")) {
                if (input == null) throw new Exception("Missing installer payload: program.zip");
                using (FileStream output = File.Create(zip)) input.CopyTo(output);
            }
            Extract(zip, source);
            string arguments = "-I -B " + Quote(Path.Combine(source, "scripts", "installer_engine.py")) +
                " --source " + Quote(source) + " --program " + Quote(program) + " --data " + Quote(data) +
                " --mode " + (fresh ? "new" : "keep") + " --package " + (Update ? "update" : "full") +
                " --result " + Quote(result);
            if (fresh) arguments += " --confirm-new";
            if (lan) arguments += " --lan-host";
            if (progress != null) arguments += " --progress";
            var info = new ProcessStartInfo(Path.Combine(source, "runtime", "python.exe"), arguments) {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardError = true,
                RedirectStandardOutput = true, WorkingDirectory = source
            };
            info.EnvironmentVariables.Remove("PYTHONHOME");
            info.EnvironmentVariables.Remove("PYTHONPATH");
            using (Process process = Process.Start(info)) {
                const string prefix = "OMR_PROGRESS ";
                process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs entry) {
                    int step;
                    if (progress != null && entry.Data != null &&
                        entry.Data.StartsWith(prefix, StringComparison.Ordinal) &&
                        Int32.TryParse(entry.Data.Substring(prefix.Length), out step) && step >= 2 && step <= 6)
                        progress.Report(step);
                };
                process.BeginOutputReadLine();
                Task<string> stderr = process.StandardError.ReadToEndAsync();
                process.WaitForExit();
                if (!File.Exists(result)) throw new Exception("The bundled installer could not run. " + stderr.Result);
            }
            string json = File.ReadAllText(result);
            if (resultPath != null) {
                Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(resultPath)));
                File.WriteAllText(resultPath, json);
            }
            var parsed = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(json);
            if ((bool)parsed["ok"]) {
                if (progress != null) progress.Report(7);
                try { Shortcuts(program, noShortcuts); }
                catch (Exception) { parsed["shortcut_note"] = "OMR installed. Start OMR.exe from the software folder if a shortcut was unavailable."; }
            }
            return parsed;
        } finally {
            try { Directory.Delete(temp, true); } catch (Exception) {}
        }
    }

    [STAThread] static int Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        if (args.Length > 0 && args[0] == "--silent") {
            var options = new Dictionary<string, string>();
            bool confirm = false, lan = false;
            for (int i = 1; i < args.Length; i++) {
                if (args[i] == "--confirm-new") { confirm = true; continue; }
                if (args[i] == "--lan-host") { lan = true; continue; }
                if (i + 1 < args.Length) options[args[i]] = args[++i];
            }
            string resultPath = options.ContainsKey("--result") ? options["--result"] : null;
            try {
                bool fresh = options.ContainsKey("--mode") && options["--mode"] == "new";
                if (fresh && !confirm) throw new Exception("Fresh database requires --confirm-new");
                var result = Run(options["--program"], options["--data"], fresh, true, resultPath, lan);
                return (bool)result["ok"] ? 0 : 1;
            } catch (Exception error) {
                if (resultPath != null) File.WriteAllText(resultPath, new JavaScriptSerializer().Serialize(new { ok = false, error = error.Message }));
                return 1;
            }
        }
        Application.Run(new Setup());
        return 0;
    }
}
