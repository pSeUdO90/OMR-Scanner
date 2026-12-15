import { analyseRaster } from './detect';
import type { TextElement, DetectionSettings } from './model';
self.onmessage=(event:MessageEvent<{width:number;height:number;buffer:ArrayBuffer;pageWidth:number;pageHeight:number;texts:TextElement[];settings:DetectionSettings}>)=>{
  try {
    const {buffer,texts,settings,...raster}=event.data;
    self.postMessage({ok:true,result:analyseRaster({...raster,pixels:new Uint8ClampedArray(buffer)},texts,settings)});
  } catch(error) { self.postMessage({ok:false,error:error instanceof Error?error.message:String(error)}); }
};
