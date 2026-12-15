import { mkdirSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { cloneGeometry, moveGridTo, resizeGrid, setGridEnd } from '../src/omrStudio/geometry';
import { mappingFromGeometry } from '../src/omrStudio/exportMapping';
import { defaultConfig, type StudioBlock } from '../src/omrStudio/layoutEngine';
import { validateStudioLayout } from '../src/omrStudio/layoutValidation';

const blocks: StudioBlock[] = [
  {id:'roll',blockId:'roll_number',dbColumnBinding:'roll_number',label:'Roll number',blockType:'GRID_DIGIT',col0:3,row0:3,cols:8,rows:10},
  {id:'questions',blockId:'questions',dbColumnBinding:'responses',label:'Questions 1–10',blockType:'GRID_MCQ',col0:18,row0:20,cols:5,rows:10,options:'ABCD',startQ:1,endQ:10},
];
const base={...cloneGeometry(),cellMm:5.5,cellWidthMm:5.5,cellHeightMm:5.5,gridCols:32,gridRows:42};
const profiles=[
  {name:'keep-top',geometry:setGridEnd(resizeGrid(moveGridTo(base,12,32),{gridRows:38},'start'),'y',250)},
  {name:'keep-bottom',geometry:resizeGrid(moveGridTo(base,18,24),{gridRows:36},'end')},
];
const directory=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../backend/tests/fixtures/grid_position');
mkdirSync(directory,{recursive:true});
for(const {name,geometry} of profiles){
  const problems=validateStudioLayout(geometry,blocks,10);
  if(problems.length)throw new Error(JSON.stringify(problems));
  const snapshot={kind:'gyana-omr-studio',version:1,config:{...defaultConfig(),title:'Movable grid '+name,questionCount:10,questionColumns:1},geometry,blocks,mapping:mappingFromGeometry(blocks,geometry)};
  writeFileSync(path.join(directory,name+'.json'),JSON.stringify(snapshot,null,2)+'\n');
  console.log(name,geometry.gridOriginXMm,geometry.gridOriginYMm,geometry.gridRows);
}
