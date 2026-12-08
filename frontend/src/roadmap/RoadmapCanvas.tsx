import { memo, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent, type Ref } from 'react';
import { CalendarDays, Check, ChevronDown, ChevronRight, Circle, Clock3, FolderKanban, GitBranch, Layers3, Lock, Pause, Play } from 'lucide-react';
import { minutes, type Timer } from '../data';
import { bounds, connector, fit, overlap, percent, typeLabel, type Box, type CanvasState, type Dependency, type Node, type Point, type Viewport } from './model';

export type CanvasControls={fit:(ids?:string[])=>void;center:(id:string)=>void;zoom:(scale:number,absolute?:boolean)=>void};
type CanvasProps={
  nodes:Node[];boxes:Record<string,Box>;state:CanvasState;dependencies:Dependency[];selection:string[];source:string|null;
  mode:'select'|'pan'|'connect';timer:Timer;controls:Ref<CanvasControls>;
  select:(ids:string[])=>void;click:(id:string,multi:boolean)=>void;expand:(id:string)=>void;
  edit:(id:string)=>void;context:(id:string,x:number,y:number)=>void;complete:(node:Node)=>void;time:(node:Node)=>void;
  resize:(id:string,width:number,height:number)=>void;move:(values:Record<string,Point>)=>void;viewport:(view:Viewport)=>void;
  hasChildren:Set<string>;drop:(file:File)=>void;
};
type Gesture = {
  kind:'pan'|'move'|'resize'|'marquee'|'clear';pointer:number;start:Point;view:Viewport;
  boxes?:Record<string,Box>;id?:string;current:Point;
};
const snap=(n:number,enabled:boolean)=>enabled?Math.round(n/24)*24:Math.round(n);
const position=(e:{clientX:number;clientY:number},element:HTMLElement)=>{
  const rect=element.getBoundingClientRect();
  return {x:e.clientX-rect.left,y:e.clientY-rect.top};
};
const close=(a:Point,b:Point)=>Math.abs(a.x-b.x)+Math.abs(a.y-b.y)<5;
const zoomAt=(view:Viewport,point:Point,next:number)=>{
  const zoom=Math.min(3,Math.max(.06,next)), ratio=zoom/view.zoom;
  return {zoom,x:point.x-(point.x-view.x)*ratio,y:point.y-(point.y-view.y)*ratio};
};

type CardProps={node:Node;box:Box;style?:CanvasState['styles'][string];selected:boolean;source:boolean;compact:boolean;
  child:boolean;collapsed:boolean;running:boolean;activate:CanvasProps['click'];begin:(event:PointerEvent,id:string,resize?:boolean)=>void;
  expand:CanvasProps['expand'];edit:CanvasProps['edit'];context:CanvasProps['context'];complete:CanvasProps['complete'];time:CanvasProps['time']};
const Card=memo(function Card({node,box,style,selected,source,compact,child,collapsed,running,activate,begin,expand,edit,context,complete,time}:CardProps){
  const task=node.type==='task', done=node.record.status==='Completed';
  const Icon=node.type==='project'?FolderKanban:node.type==='phase'?Layers3:node.record.parent_id?Circle:GitBranch;
  const status=node.blocked?'Blocked':node.record.status;
  const size={left:box.x,top:box.y,width:box.width,height:box.height,'--node-custom':style?.color} as CSSProperties;
  return <article className={'rm-card'+(selected?' selected':'')+(source?' source':'')} style={size} data-type={node.type==='task'&&node.record.parent_id?'subtask':node.type}
    data-shape={style?.shape??'rounded'} data-compact={compact}
    onPointerDown={e=>begin(e,node.id)}
    onDoubleClick={e=>{if(!(e.target as HTMLElement).closest('button'))edit(node.id);}}
    onContextMenu={e=>{e.preventDefault();context(node.id,e.clientX,e.clientY);}}>
    <div className="rm-card-body">
      <div className="rm-card-top"><span className="rm-card-kind">{style?.icon||node.record.icon||<Icon size={14}/>} {typeLabel(node)}{node.ordinal?' '+node.ordinal:''}</span>
        <span className="rm-card-controls">{style?.locked&&<Lock size={13}/>}
          {child&&<button className="rm-node-action" type="button" aria-label={(collapsed?'Expand ':'Collapse ')+node.record.title}
            aria-expanded={!collapsed} title={collapsed?'Expand branch':'Collapse branch'} onClick={()=>expand(node.id)}>{collapsed?<ChevronRight size={17}/>:<ChevronDown size={17}/>}</button>}
        </span></div>
      <div className="rm-card-title">
        {task&&<button className="rm-node-action rm-task-check" type="button" aria-label={(done?'Reopen ':'Complete ')+node.record.title}
          title={done?'Reopen task':'Complete task'} onClick={()=>complete(node)}>{done?<Check size={16}/>:<Circle size={15}/>}</button>}
        <button type="button" className="rm-card-name" title={node.record.title} aria-pressed={selected} onClick={e=>activate(node.id,e.ctrlKey||e.metaKey||e.shiftKey)}
          onDoubleClick={e=>{e.stopPropagation();edit(node.id);}}>{node.record.title}</button>
      </div>
      {!compact&&<div className="rm-card-details">
        <div className="rm-card-facts"><span>{task?status+' · '+node.record.priority:node.type==='phase'?node.children_count+' main tasks':node.completed+'/'+node.total+' tasks'}</span>
          {(child||!task)&&<strong>{percent(node)}%</strong>}</div>
        {(child||!task)&&<div className="rm-node-progress" role="progressbar" aria-label={'Progress for '+node.record.title} aria-valuenow={percent(node)}><i style={{width:percent(node)+'%'}}/></div>}
        <div className="rm-card-facts rm-card-footer">
          <button type="button" className={'rm-node-date deadline--'+node.deadline.state} title={node.record.due_date||'Set deadline'} onClick={()=>edit(node.id)}><CalendarDays size={13}/>{node.deadline.text}</button>
          {task&&<button className="rm-node-action" type="button" title={running?'Pause timer':'Open timer'} aria-label={(running?'Pause timer for ':'Open timer for ')+node.record.title} onClick={()=>time(node)}>{running?<Pause size={14}/>:<Play size={14}/>}</button>}
          {(!!node.seconds||!!node.record.estimate_minutes)&&<span title={`${minutes(node.seconds/60)} tracked · ${minutes(node.record.estimate_minutes||0)} estimated`}>
            <Clock3 size={12}/> {minutes(node.seconds/60)}{node.record.estimate_minutes?' / '+minutes(node.record.estimate_minutes):''}</span>}
        </div>
      </div>}
    </div>
    {!style?.locked&&<span className="rm-size-handle" title="Resize node" onPointerDown={e=>begin(e,node.id,true)}/>}
  </article>;
});

export default function RoadmapCanvas(p:CanvasProps){
  const container=useRef<HTMLDivElement>(null);
  const [size,setSize]=useState({width:0,height:0});
  const [preview,setPreview]=useState<{view?:Viewport;boxes?:Record<string,Box>;selection?:Box}>({});
  const live=useRef<Gesture|null>(null);
  const pending=useRef(0);
  const space=useRef(false);
  const wheel=useRef<{value:Viewport;timeout:number}|null>(null);
  const [dragFile,setDragFile]=useState(false);
  const props=useRef(p);
  props.current=p;
  const pointer=useRef(begin);
  pointer.current=begin;
  const actions=useMemo(()=>({
    activate:(...args:Parameters<CanvasProps['click']>)=>props.current.click(...args),
    begin:(...args:Parameters<CardProps['begin']>)=>pointer.current(...args),
    expand:(id:string)=>props.current.expand(id),edit:(id:string)=>props.current.edit(id),
    context:(...args:Parameters<CanvasProps['context']>)=>props.current.context(...args),
    complete:(node:Node)=>props.current.complete(node),time:(node:Node)=>props.current.time(node),
  }),[]);
  const view=preview.view??p.state.viewport;
  const actual=useMemo(()=>({...p.boxes,...preview.boxes}),[p.boxes,preview.boxes]);
  const all=useMemo(()=>bounds(Object.values(actual)),[actual]);
  const byID=useMemo(()=>new Map(p.nodes.map(n=>[n.id,n])),[p.nodes]);
  const screen={x:(-view.x-130)/view.zoom,y:(-view.y-130)/view.zoom,width:(size.width+260)/view.zoom,height:(size.height+260)/view.zoom};
  const onScreen=p.nodes.filter(n=>actual[n.id]&&overlap(screen,actual[n.id]));
  const selected=new Set(p.selection);
  const collapsed=useMemo(()=>new Set(p.state.collapsed),[p.state.collapsed]);
  const edges=useMemo(()=>[
    ...p.nodes.filter(n=>n.parent).map(n=>({source:n.parent!,target:n.id,kind:'hierarchy'})),
    ...p.state.relations.map(e=>({...e,kind:'relation'})),
    ...p.dependencies.map(e=>({...e,kind:'dependency'})),
  ],[p.nodes,p.state.relations,p.dependencies]);
  const viewport=p.viewport;
  useImperativeHandle(p.controls,()=>({
    fit(ids){
      const subset=ids?.map(id=>actual[id]).filter(Boolean);
      viewport(fit(subset?.length?bounds(subset):all,size.width,size.height));
    },
    center(id){
      const box=actual[id];
      if(!box)return;
      const zoom=Math.max(.8,p.state.viewport.zoom);
      viewport({zoom,x:size.width/2-(box.x+box.width/2)*zoom,y:size.height/2-(box.y+box.height/2)*zoom});
    },
    zoom(scale,absolute){
      viewport(zoomAt(p.state.viewport,{x:size.width/2,y:size.height/2},absolute?scale:p.state.viewport.zoom*scale));
    }
  }),[actual,all,size,p.state.viewport,viewport]);
  useLayoutEffect(()=>{
    const element=container.current!;
    const observer=new ResizeObserver(()=>setSize({width:element.clientWidth,height:element.clientHeight}));
    observer.observe(element);
    return ()=>observer.disconnect();
  },[]);
  useEffect(()=>{
    const element=container.current!;
    function onWheel(event:WheelEvent){
      event.preventDefault();
      const current=props.current;
      const start=wheel.current?.value??current.state.viewport;
      const point=position(event,element);
      const delta=event.deltaY*(event.deltaMode===1?16:1);
      const next=current.state.preferences.wheelZoom||event.ctrlKey
        ?zoomAt(start,point,start.zoom*Math.exp(-delta*.0018))
        :{...start,x:start.x-event.deltaX-(event.shiftKey?delta:0),y:start.y-(event.shiftKey?0:delta)};
      window.clearTimeout(wheel.current?.timeout);
      setPreview({view:next});
      wheel.current={value:next,timeout:window.setTimeout(finishWheel,170)};
    }
    function finishWheel(){
      if(!wheel.current)return;
      window.clearTimeout(wheel.current.timeout);
      props.current.viewport(wheel.current.value);
      wheel.current=null;
      setPreview({});
    }
    function key(event:KeyboardEvent){
      const target=event.target as HTMLElement;
      if((event.code==='Space'||event.key==='Escape')&&!target?.closest('input, textarea, select, button, [contenteditable], dialog')){
        if(event.code==='Space'){
          space.current=event.type==='keydown';
          if(space.current)event.preventDefault();
        }else if(live.current){
          live.current=null;setPreview({});
        }
      }
    }
    function blur(){space.current=false;}
    element.addEventListener('wheel',onWheel,{passive:false});
    window.addEventListener('keydown',key);window.addEventListener('keyup',key);window.addEventListener('blur',blur);
    return ()=>{
      if(wheel.current){
        window.clearTimeout(wheel.current.timeout);
        props.current.viewport(wheel.current.value);
      }
      cancelAnimationFrame(pending.current);
      element.removeEventListener('wheel',onWheel);
      window.removeEventListener('keydown',key);window.removeEventListener('keyup',key);window.removeEventListener('blur',blur);
    };
  },[]);
  function begin(e:PointerEvent,id?:string,resize=false){
    if(e.button!==0&&e.button!==1)return;
    const pan=e.button===1||space.current||p.mode==='pan';
    const button=(e.target as HTMLElement).closest('button');
    if(!resize&&button&&(!pan&&(!id||!button.classList.contains('rm-card-name'))))return;
    if((e.target as HTMLElement).closest('.rm-map,.rm-overlay'))return;
    if(id)e.stopPropagation();
    if(id&&p.mode==='connect'&&!pan&&!resize){
      if(!button)p.click(id,false);
      return;
    }
    const element=container.current!,point=position(e,element);
    const startView=wheel.current?.value??p.state.viewport;
    if(wheel.current){window.clearTimeout(wheel.current.timeout);p.viewport(wheel.current.value);wheel.current=null;}
    let kind:Gesture['kind']=pan?'pan':id?resize?'resize':'move':e.shiftKey?'marquee':'clear';
    if(id&&p.state.styles[id]?.locked&&!pan)kind='clear';
    const ids=id?(selected.has(id)?p.selection:[id]):[];
    const boxes=Object.fromEntries(ids.filter(key=>p.boxes[key]&&!p.state.styles[key]?.locked).map(key=>[key,p.boxes[key]]));
    live.current={kind,pointer:e.pointerId,start:point,current:point,view:startView,id,boxes};
    if(pan)e.preventDefault();
    // Capture background gestures immediately. Node buttons keep normal click and focus behavior.
    if(!button||pan)element.setPointerCapture(e.pointerId);
  }
  function values(gesture:Gesture){
    const {kind,start,current,view:original,id,boxes}=gesture,dx=current.x-start.x,dy=current.y-start.y;
    if(kind==='pan')return {view:{...original,x:original.x+dx,y:original.y+dy}};
    if(kind==='marquee')return {selection:{x:Math.min(start.x,current.x),y:Math.min(start.y,current.y),width:Math.abs(dx),height:Math.abs(dy)}};
    if(kind==='move')return {boxes:Object.fromEntries(Object.entries(boxes??{}).map(([key,b])=>[key,
      {...b,x:snap(b.x+dx/original.zoom,p.state.preferences.snap),y:snap(b.y+dy/original.zoom,p.state.preferences.snap)}]))};
    if(kind==='resize'&&id&&boxes?.[id]){
      const b=boxes[id];
      return {boxes:{[id]:{...b,width:Math.min(720,Math.max(140,snap(b.width+dx/original.zoom,p.state.preferences.snap))),
        height:Math.min(480,Math.max(72,snap(b.height+dy/original.zoom,p.state.preferences.snap)))}}};
    }
    return {};
  }
  function move(e:PointerEvent){
    const gesture=live.current;
    if(!gesture||gesture.pointer!==e.pointerId)return;
    gesture.current=position(e,container.current!);
    if(close(gesture.current,gesture.start))return;
    if(!container.current!.hasPointerCapture(e.pointerId))container.current!.setPointerCapture(e.pointerId);
    if(!pending.current)pending.current=requestAnimationFrame(()=>{pending.current=0;if(live.current)setPreview(values(live.current));});
  }
  function release(e:PointerEvent){
    const gesture=live.current;
    if(!gesture||gesture.pointer!==e.pointerId)return;
    live.current=null;
    cancelAnimationFrame(pending.current);pending.current=0;
    setPreview({});
    const point=position(e,container.current!);
    if(close(point,gesture.start)){
      if(gesture.id){
        if(!(e.target as HTMLElement).closest('button')&&gesture.kind!=='resize'&&gesture.kind!=='pan')
          p.click(gesture.id,e.ctrlKey||e.metaKey||e.shiftKey);
      }else if(gesture.kind==='clear')p.select([]);
      return;
    }
    gesture.current=point;
    const delta=values(gesture);
    if(delta.view)p.viewport(delta.view);
    if(delta.selection){
      const rect=delta.selection;
      p.select(Object.keys(actual).filter(id=>overlap(rect,{x:actual[id].x*view.zoom+view.x,y:actual[id].y*view.zoom+view.y,
        width:actual[id].width*view.zoom,height:actual[id].height*view.zoom})));
    }
    if(delta.boxes){
      if(gesture.kind==='resize'&&gesture.id){
        const {width,height}=delta.boxes[gesture.id];
        p.resize(gesture.id,width,height);
      }else{
        p.select(Object.keys(delta.boxes));
        p.move(Object.fromEntries(Object.entries(delta.boxes).map(([id,{x,y}])=>[id,{x,y}])));
      }
    }
  }
  const mapWidth=164,mapHeight=100;
  const mapScale=Math.min((mapWidth-14)/all.width,(mapHeight-14)/all.height);
  const mapX=(mapWidth-all.width*mapScale)/2-all.x*mapScale,mapY=(mapHeight-all.height*mapScale)/2-all.y*mapScale;
  function mini(e:PointerEvent<SVGSVGElement>){
    const rect=e.currentTarget.getBoundingClientRect();
    const x=(e.clientX-rect.left-mapX)/mapScale,y=(e.clientY-rect.top-mapY)/mapScale;
    p.viewport({...view,x:size.width/2-x*view.zoom,y:size.height/2-y*view.zoom});
  }
  return <div ref={container} tabIndex={0} className={'rm-canvas '+(dragFile?'rm-drop-active':'')} data-tool={p.mode} data-grid={p.state.preferences.grid}
    aria-label="Roadmap canvas" style={{'--grid-size':Math.max(12,24*view.zoom)+'px','--grid-x':view.x+'px','--grid-y':view.y+'px'} as CSSProperties}
    onPointerDown={e=>begin(e)} onPointerMove={move} onPointerUp={release} onPointerCancel={()=>{live.current=null;setPreview({});}}
    onDragOver={e=>{if(e.dataTransfer.types.includes('Files')){e.preventDefault();setDragFile(true);}}}
    onDragLeave={e=>{if(!e.currentTarget.contains(e.relatedTarget as Element))setDragFile(false);}}
    onDrop={e=>{e.preventDefault();setDragFile(false);const file=e.dataTransfer.files[0];if(file)p.drop(file);}}>
    <svg className="rm-wires" aria-hidden="true">
      <defs><marker id="rm-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" className="rm-arrow"/></marker></defs>
      <g transform={'translate('+view.x+' '+view.y+') scale('+view.zoom+')'}>
        {edges.map((edge,i)=>{
          const a=actual[edge.source],b=actual[edge.target];
          if(!a||!b||!overlap(screen,bounds([a,b])))return null;
          return <path key={edge.kind+edge.source+edge.target+i} d={connector(a,b,p.state.preferences.arrow==='straight')}
            className={'rm-wire rm-wire-'+edge.kind} markerEnd={edge.kind==='dependency'||p.state.preferences.layout==='flow'?'url(#rm-arrow)':undefined}/>;
        })}
      </g>
    </svg>
    <div className="rm-plane" style={{transform:'translate('+view.x+'px,'+view.y+'px) scale('+view.zoom+')'}}>
      {onScreen.map(node=><Card key={node.id} node={node} box={actual[node.id]} style={p.state.styles[node.id]} selected={selected.has(node.id)}
        source={p.source===node.id} compact={p.state.preferences.compact||view.zoom<.54} child={p.hasChildren.has(node.id)} collapsed={collapsed.has(node.id)}
        running={node.type==='task'&&p.timer.task_id===node.record.id&&p.timer.state==='running'} {...actions}/>)}
    </div>
    {preview.selection&&<div className="rm-marquee" style={{left:preview.selection.x,top:preview.selection.y,width:preview.selection.width,height:preview.selection.height}}/>}
    {dragFile&&<div className="rm-drop-label">Drop a roadmap file to preview</div>}
    {!p.nodes.length&&<div className="rm-canvas-empty">No nodes match this view.</div>}
    {p.state.preferences.minimap&&!!p.nodes.length&&<svg className="rm-map" width={mapWidth} height={mapHeight} tabIndex={0} role="img"
      aria-label="Minimap. Click to center the canvas. Use arrow keys to pan." onPointerDown={e=>{e.stopPropagation();e.currentTarget.setPointerCapture(e.pointerId);mini(e);}}
      onPointerMove={e=>{if(e.currentTarget.hasPointerCapture(e.pointerId))mini(e);}} onKeyDown={e=>{
        const dx=e.key==='ArrowLeft'?80:e.key==='ArrowRight'?-80:0,dy=e.key==='ArrowUp'?80:e.key==='ArrowDown'?-80:0;
        if(dx||dy){e.preventDefault();p.viewport({...view,x:view.x+dx,y:view.y+dy});}
      }}>
      {Object.entries(actual).map(([id,b])=><rect key={id} className={'rm-map-node '+(byID.get(id)?.type??'')} x={b.x*mapScale+mapX} y={b.y*mapScale+mapY}
        width={Math.max(2,b.width*mapScale)} height={Math.max(2,b.height*mapScale)} rx="2"/>)}
      <rect className="rm-map-view" x={mapX-view.x/view.zoom*mapScale} y={mapY-view.y/view.zoom*mapScale}
        width={size.width/view.zoom*mapScale} height={size.height/view.zoom*mapScale} rx="3"/>
    </svg>}
    <div className="rm-canvas-scale rm-overlay">{Math.round(view.zoom*100)}%</div>
  </div>;
}
