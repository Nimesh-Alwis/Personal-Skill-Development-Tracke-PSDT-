import type { Deadline, Task } from '../data';

export type Layout = 'tree'|'horizontal'|'mind'|'flow';
export type Point = {x:number;y:number};
export type Viewport = Point & {zoom:number};
export type Box = Point & {width:number;height:number};
export type Shape = 'rounded'|'rectangle'|'circle'|'diamond'|'pill'|'note';
export type Style = {width?:number;height?:number;color?:string;icon?:string;shape?:Shape;locked?:boolean};
export type Relation = {source:string;target:string};
export type Dependency = Relation & {kind:'FS'|'SS'|'FF'|'SF';enforce:boolean};
export type Preferences = {
  layout:Layout;grid:boolean;snap:boolean;compact:boolean;minimap:boolean;wheelZoom:boolean;
  inspector:boolean;library:boolean;outline:boolean;inspectorWidth:number;gapX:number;gapY:number;arrow:'curve'|'straight';
};
export type CanvasState = {
  preferences:Preferences;viewport:Viewport;positions:Partial<Record<Layout,Record<string,Point>>>;
  styles:Record<string,Style>;collapsed:string[];hidden:string[];relations:Relation[];
};
export type Roadmap = {id:number;title:string;description:string;project_id:number|null;archived:number;muted:number;
  project_archived:number;project_title:string};
export type Node = {id:string;type:'project'|'phase'|'task';parent:string|null;depth:number;deadline:Deadline;blocked:boolean;ordinal?:number;children_count?:number;
  total:number;completed:number;seconds:number;record:Task & {icon?:string}};
export type Graph = {roadmap:Roadmap;nodes:Node[];dependencies:Dependency[];state:Partial<CanvasState>;revision:number};
export type PreviewNode = {id:string;type:Node['type'];parent:string|null;title:string;description?:string;status?:string;
  priority?:string;due_date?:string;start_date?:string;scheduled_date?:string;estimate_minutes?:number|string;notes?:string;tags?:string};
export type RoadmapDocument = {format:'toodle-roadmap';version:1;nodes:PreviewNode[];dependencies:Dependency[];
  canvas?:CanvasState;warnings?:string[]};
export const dependencyTypes={FS:'Finish to start',SS:'Start to start',FF:'Finish to finish',SF:'Start to finish'} as const;
export const modes:Record<Layout,string>={tree:'Tree · vertical',horizontal:'Tree · horizontal',mind:'Mind map',flow:'Flowchart'};
export const typeLabel=(n:Node)=>n.type==='project'?'Project':n.type==='phase'?'Phase':n.record.parent_id?'Subtask':'Main task';
export const percent=(n:Node)=>n.total?Math.round(n.completed/n.total*100):0;
export const overlap=(a:Box,b:Box,pad=0)=>a.x<b.x+b.width+pad&&a.x+a.width+pad>b.x&&a.y<b.y+b.height+pad&&a.y+a.height+pad>b.y;
export const viewportDefault:Viewport={x:0,y:0,zoom:1};
export const preferencesDefault:Preferences={layout:'tree',grid:true,snap:false,minimap:true,compact:false,wheelZoom:true,
  inspector:true,library:true,outline:false,inspectorWidth:285,gapX:76,gapY:84,arrow:'curve'};
export const childrenOf=<T extends {parent:string|null}>(nodes:T[])=>{
  const result=new Map<string|null,T[]>();
  for(const node of nodes){
    const group=result.get(node.parent);
    if(group)group.push(node);else result.set(node.parent,[node]);
  }
  return result;
};
export function initialState(graph:Graph):CanvasState{
  return {positions:{},styles:{},collapsed:graph.nodes.filter(n=>n.depth>=1&&n.type!=='project').map(n=>n.id),
    hidden:[],relations:[],...graph.state,viewport:{...viewportDefault,...graph.state.viewport},
    preferences:{...preferencesDefault,...graph.state.preferences}};
}
export function members(nodes:Node[],root:string):Set<string>{
  const groups=childrenOf(nodes);
  const result=new Set<string>();
  function visit(id:string){result.add(id);for(const child of groups.get(id)||[])visit(child.id);}
  visit(root);
  return result;
}
export function showing(nodes:Node[],state:CanvasState,focus:string|null,filter:((n:Node)=>boolean)|null){
  const groups=childrenOf(nodes), byID=new Map(nodes.map(n=>[n.id,n]));
  const hidden=new Set(state.hidden), collapsed=new Set(state.collapsed), include=new Set<string>();
  const root=focus||'root';
  if(filter)for(const node of nodes)if(filter(node)){
    let ancestor:Node|undefined=node;
    while(ancestor){include.add(ancestor.id);ancestor=ancestor.parent?byID.get(ancestor.parent):undefined;}
  }
  const visible:Node[]=[];
  function visit(node:Node){
    if(hidden.has(node.id)||filter&&!include.has(node.id))return;
    visible.push(node);
    if(focus||filter||!collapsed.has(node.id))for(const child of groups.get(node.id)||[])visit(child);
  }
  const entry=byID.get(root);
  if(entry)visit(entry);
  return visible;
}
const dims=(node:Node,state:CanvasState)=>({
  width:state.styles[node.id]?.width??(node.type==='project'?268:235),
  height:state.styles[node.id]?.height??(state.preferences.compact?78:node.type==='project'?144:128),
});

export function arrange(nodes:Node[],state:CanvasState,dependencies:Dependency[],reset=false):Record<string,Box>{
  if(!nodes.length)return {};
  const {layout,gapX,gapY}=state.preferences;
  const sideways=layout==='horizontal'||layout==='flow';
  const groups=childrenOf(nodes);
  const byID=new Map(nodes.map(n=>[n.id,n]));
  const dimension=Object.fromEntries(nodes.map(n=>[n.id,dims(n,state)]));
  const result:Record<string,Box>={};
  if(layout==='mind'){
    const rings=new Map<number,Node[]>();
    const base=nodes[0].depth;
    for(const node of nodes){
      const depth=node.depth-base;
      const ring=rings.get(depth)??[];
      ring.push(node);rings.set(depth,ring);
    }
    let radius=0,previous=0;
    for(const [depth,ring] of rings){
      const diameter=Math.max(...ring.map(n=>Math.hypot(dimension[n.id].width,dimension[n.id].height)));
      if(depth)radius=Math.max(radius+(diameter+previous)/2+Math.max(gapX,gapY),
        ring.length>1?(diameter+gapX)/(2*Math.sin(Math.PI/ring.length)):0);
      ring.forEach((node,i)=>{
        const angle=2*Math.PI*i/ring.length-Math.PI/2;
        const size=dimension[node.id];
        result[node.id]={x:Math.cos(angle)*radius-size.width/2,y:Math.sin(angle)*radius-size.height/2,...size};
      });
      previous=diameter;
    }
  }else if(layout==='flow'){
    const ranks=new Map(nodes.map(n=>[n.id,n.depth-nodes[0].depth]));
    const outgoing=new Map<string,string[]>();
    const incoming=new Map(nodes.map(n=>[n.id,0]));
    const active=dependencies.filter(e=>byID.has(e.source)&&byID.has(e.target));
    for(const edge of active){
      const list=outgoing.get(edge.source)??[];
      list.push(edge.target);outgoing.set(edge.source,list);
      incoming.set(edge.target,(incoming.get(edge.target)??0)+1);
    }
    const queue=nodes.filter(n=>incoming.get(n.id)===0).map(n=>n.id);
    for(let i=0;i<queue.length;i++){
      const id=queue[i];
      for(const next of outgoing.get(id)??[]){
        ranks.set(next,Math.max(ranks.get(next)!,ranks.get(id)!+1));
        incoming.set(next,incoming.get(next)!-1);
        if(!incoming.get(next))queue.push(next);
      }
    }
    const lanes=new Map<number,Node[]>();
    for(const node of nodes){const rank=ranks.get(node.id)!;const lane=lanes.get(rank)??[];lane.push(node);lanes.set(rank,lane);}
    let x=0;
    for(const [,lane] of [...lanes].sort(([a],[b])=>a-b)){
      let y=-(lane.reduce((sum,n)=>sum+dimension[n.id].height+gapY,0)-gapY)/2;
      for(const node of lane){
        const size=dimension[node.id];
        result[node.id]={x,y,...size};y+=size.height+gapY;
      }
      x+=Math.max(...lane.map(n=>dimension[n.id].width))+gapX;
    }
  }else{
    const layerSize:number[]=[];
    const depthBase=nodes[0].depth;
    for(const node of nodes){
      const depth=node.depth-depthBase;
      const size=dimension[node.id];
      layerSize[depth]=Math.max(layerSize[depth]||0,sideways?size.width:size.height);
    }
    const layerStart=layerSize.map((_,i)=>layerSize.slice(0,i).reduce((sum,value)=>sum+value+(sideways?gapX:gapY),0));
    const gap=sideways?gapY:gapX;
    function visit(node:Node,start:number):{span:number;ids:string[]}{
      const size=dimension[node.id], across=sideways?size.height:size.width;
      const ids=[node.id];
      let spread=0;
      const children=groups.get(node.id)??[];
      for(const child of children){
        const group=visit(child,start+spread);
        spread+=group.span+gap;ids.push(...group.ids);
      }
      if(children.length)spread-=gap;
      const span=Math.max(across,spread);
      const offset=(span-spread)/2;
      if(children.length&&offset)for(const id of ids.slice(1)){
        if(sideways)result[id].y+=offset;else result[id].x+=offset;
      }
      const cross=start+(span-across)/2,layer=layerStart[node.depth-depthBase];
      result[node.id]={x:sideways?layer:cross,y:sideways?cross:layer,...size};
      return {span,ids};
    }
    visit(nodes[0],0);
  }
  const saved=state.positions[layout]??{};
  const fixed=nodes.filter(n=>saved[n.id]&&(!reset||state.styles[n.id]?.locked));
  for(const node of fixed)Object.assign(result[node.id],saved[node.id]);
  if(fixed.length){
    const fixedIDs=new Set(fixed.map(n=>n.id));
    const obstacles=fixed.map(n=>result[n.id]);
    const shifted:Box[]=[];
    for(const node of nodes){
      if(fixedIDs.has(node.id))continue;
      const box=result[node.id];
      const hits=(other:Box)=>overlap(box,other,16);
      const candidates=[...obstacles,...shifted];
      let obstacle=candidates.find(hits);
      const original=box.y;
      while(obstacle){box.y=obstacle.y+obstacle.height+18;obstacle=candidates.find(hits);}
      if(box.y!==original)shifted.push(box);
    }
  }
  return result;
}

export function bounds(boxes:Box[]):Box{
  if(!boxes.length)return {x:0,y:0,width:1,height:1};
  let x=Infinity,y=Infinity,right=-Infinity,bottom=-Infinity;
  for(const box of boxes){x=Math.min(x,box.x);y=Math.min(y,box.y);right=Math.max(right,box.x+box.width);bottom=Math.max(bottom,box.y+box.height);}
  return {x,y,width:right-x,height:bottom-y};
}
export function fit(box:Box,width:number,height:number,max=1.18):Viewport{
  const zoom=Math.max(.06,Math.min(max,(width-80)/box.width,(height-76)/box.height));
  return {zoom,x:(width-box.width*zoom)/2-box.x*zoom,y:(height-box.height*zoom)/2-box.y*zoom};
}

export function connector(a:Box,b:Box,straight=false){
  const ax=a.x+a.width/2,ay=a.y+a.height/2,bx=b.x+b.width/2,by=b.y+b.height/2;
  const dx=bx-ax,dy=by-ay;
  const horizontal=Math.abs(dx)/(a.width+b.width)>Math.abs(dy)/(a.height+b.height);
  const sx=horizontal?ax+Math.sign(dx)*a.width/2:ax;
  const sy=horizontal?ay:ay+Math.sign(dy)*a.height/2;
  const tx=horizontal?bx-Math.sign(dx)*b.width/2:bx;
  const ty=horizontal?by:by-Math.sign(dy)*b.height/2;
  if(straight)return ['M',sx,sy,'L',tx,ty].join(' ');
  return horizontal?['M',sx,sy,'C',(sx+tx)/2,sy,(sx+tx)/2,ty,tx,ty].join(' '):
    ['M',sx,sy,'C',sx,(sy+ty)/2,tx,(sy+ty)/2,tx,ty].join(' ');
}
