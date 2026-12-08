import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { Archive, ArrowDown, ArrowRight, ArrowUp, Check, ChevronDown, ChevronRight, Clock3, Copy, Download, Expand,
  Focus, GitBranch, Grid3X3, Layers3, ListTree, Minus, MousePointer2, Move, PanelLeft, PanelRight, Pencil, Plus,
  Redo2, Search, Settings2, Trash2, Undo2, X } from 'lucide-react';
import { call, type Timer, type Workspace } from '../data';
import { Button, Field, Modal } from '../ui';
import RoadmapCanvas,{ type CanvasControls } from './RoadmapCanvas';
import RoadmapExport,{ exportDocument } from './RoadmapExport';
import { DependencyDialog, DependencyRows, NodeEditor, NodeProperties, RoadmapTime } from './RoadmapProperties';
import { FormDialog, Tool, type Actions } from './RoadmapWorkspace';
import { message } from './RoadmapImport';
import { arrange, childrenOf, members, modes, showing, type CanvasState, type Dependency, type Graph, type Layout,
  type Node, type Point, type Preferences, type Roadmap, type RoadmapDocument, type Style, type Viewport } from './model';
import { useRoadmapState } from './useRoadmapState';

type Props={graph:Graph;active?:Roadmap;data:Workspace;timer:Timer;api:Actions;openProject:(id:number)=>void;library:ReactNode;
  onDrop:(file:File)=>void;openView:(id:number)=>void;onLink:()=>void;onImport:()=>void;onDuplicate:(doc:RoadmapDocument)=>Promise<void>};
type Dialog={type:'edit'|'time'|'delete'|'complete'|'move'|'inline';id:string}|
  {type:'add';parent:string;phase:boolean}|{type:'dependency';edge:Partial<Dependency>;relation?:boolean}|
  {type:'export'|'settings'|'rename'|'template'};
type HistoryEntry={apply:(redo:boolean)=>void|Promise<void>};
const filters=['Pending','Completed','In Progress','Blocked','Overdue','Due today','Upcoming','High priority'];
const nextPaint=(callback:()=>void)=>requestAnimationFrame(()=>requestAnimationFrame(callback));
let internalClipboard:RoadmapDocument|null=null;

export default function RoadmapView(p:Props){
  const {graph,data,timer,api,active}=p;
  const id=graph.roadmap.id, project=graph.roadmap.project_id;
  const {state,status,update,ref,flush}=useRoadmapState(graph,api.notify);
  const [selection,setSelection]=useState<string[]>(['root']);
  const [focus,setFocus]=useState<string|null>(null);
  const [filter,setFilter]=useState('');
  const [tool,setTool]=useState<'select'|'pan'|'connect'>('select');
  const [source,setSource]=useState<string|null>(null);
  const [query,setQuery]=useState('');
  const [dialog,setDialog]=useState<Dialog|null>(null);
  const [menu,setMenu]=useState<{id:string;x:number;y:number}|null>(null);
  const [,refreshHistory]=useState(0);
  const [outlineLimit,setOutlineLimit]=useState(150);
  const [level,setLevel]=useState('1');
  const [inlineTitle,setInlineTitle]=useState('');
  const undo=useRef<HistoryEntry[]>([]),redo=useRef<HistoryEntry[]>([]);
  const replaying=useRef(false);
  const controls=useRef<CanvasControls>(null);
  const workspace=useRef<HTMLDivElement>(null);
  const byID=useMemo(()=>new Map(graph.nodes.map(n=>[n.id,n])),[graph.nodes]);
  const hasChildren=useMemo(()=>new Set([...childrenOf(graph.nodes).keys()].filter((key):key is string=>key!==null)),[graph.nodes]);
  const picked=byID.get(selection.at(-1)??'');
  const root=byID.get('root')!;
  const shown=useMemo(()=>showing(graph.nodes,state,focus&&byID.has(focus)?focus:null,filter?n=>{
    if(n.type!=='task')return false;
    const row=n.record;
    switch(filter){
      case 'Pending': return row.status!=='Completed';
      case 'In Progress': return row.status==='In Progress';
      case 'Completed': return row.status==='Completed';
      case 'Blocked': return n.blocked;
      case 'Overdue': return n.deadline.state==='overdue';
      case 'Due today': return row.due_date===data.today&&row.status!=='Completed';
      case 'Upcoming': return !!row.due_date&&row.due_date>=data.today&&row.status!=='Completed';
      case 'High priority': return ['Critical','High'].includes(row.priority);
      default:return true;
    }
  }:null),[graph.nodes,state.collapsed,state.hidden,focus,filter,byID,data.today]);
  const boxes=useMemo(()=>arrange(shown,state,graph.dependencies),[shown,state.positions,state.styles,state.preferences,graph.dependencies]);
  const results=useMemo(()=>query.trim()?graph.nodes.filter(n=>[n.record.title,n.record.description,n.record.notes,n.record.tags,
    n.record.priority].join(' ').toLowerCase().includes(query.trim().toLowerCase())).slice(0,40):[],[query,graph.nodes]);
  const pref=state.preferences;
  const send=<T,>(action:string,values:object={})=>api.mutate<T>('roadmap_command',{action,identifier:id,values});
  const report=(error:unknown)=>api.notify(message(error));
  function history(entry:HistoryEntry){
    undo.current.push(entry);if(undo.current.length>80)undo.current.shift();
    redo.current=[];refreshHistory(n=>n+1);
  }
  function change(patch:Partial<CanvasState>,record=true){
    const before:Partial<CanvasState>={};
    for(const key of Object.keys(patch) as (keyof CanvasState)[])Object.assign(before,{[key]:ref.current[key]});
    update({...ref.current,...patch});
    if(record)history({apply:forward=>update({...ref.current,...(forward?patch:before)})});
  }
  async function replay(forward=false){
    if(replaying.current)return;
    const list=forward?redo.current:undo.current,entry=list.at(-1);
    if(!entry)return;
    replaying.current=true;
    try{await entry.apply(forward);list.pop();(forward?undo.current:redo.current).push(entry);refreshHistory(n=>n+1);}
    catch(reason){report(reason);}finally{replaying.current=false;}
  }
  const viewport=useCallback((viewport:Viewport)=>update({...ref.current,viewport}),[update,ref]);
  const zoom=(factor:number,absolute=false)=>controls.current?.zoom(factor,absolute);
  const fit=(ids?:string[])=>nextPaint(()=>controls.current?.fit(ids));
  const option=(patch:Partial<Preferences>)=>change({preferences:{...ref.current.preferences,...patch}});
  const toggleOption=(key:'grid'|'snap'|'inspector'|'minimap'|'outline'|'library'|'compact'|'wheelZoom')=>option({[key]:!ref.current.preferences[key]});
  const clear=()=>{setSelection([]);setSource(null);};
  function collapse(ids:string[],expand:boolean){
    const changed=new Set(ref.current.collapsed);
    for(const node of ids)expand?changed.delete(node):changed.add(node);
    change({collapsed:[...changed]});
  }
  const toggle=(id:string)=>collapse([id],ref.current.collapsed.includes(id));
  function choose(id:string,multi=false){
    if(tool==='connect'){
      if(!source){setSource(id);setSelection([id]);}
      else if(id!==source){setDialog({type:'dependency',edge:{source,target:id},relation:!source.startsWith('t')||!id.startsWith('t')});setSource(null);}
    }else if(multi)setSelection(items=>items.includes(id)?items.filter(key=>key!==id):[...items,id]);
    else{setSelection([id]);if(hasChildren.has(id)&&!focus&&!filter)toggle(id);}
  }
  function locate(id:string){
    const collapsed=new Set(ref.current.collapsed),hidden=new Set(ref.current.hidden);
    let node=byID.get(id);
    while(node){collapsed.delete(node.id);hidden.delete(node.id);node=node.parent?byID.get(node.parent):undefined;}
    setQuery('');setFocus(null);setFilter('');setSelection([id]);setTool('select');
    change({collapsed:[...collapsed],hidden:[...hidden]},false);
    nextPaint(()=>controls.current?.center(id));
  }
  function branch(id:string|null){
    setFocus(id);setFilter('');if(id)setSelection([id]);setMenu(null);fit();
  }
  function smart(){
    const layout=ref.current.preferences.layout;
    const keep={...ref.current.positions[layout]};
    for(const [node,box] of Object.entries(arrange(shown,ref.current,graph.dependencies,true)))keep[node]={x:box.x,y:box.y};
    change({positions:{...ref.current.positions,[layout]:keep}});fit();
  }
  function move(values:Record<string,Point>){
    if(!Object.keys(values).length)return;
    const layout=ref.current.preferences.layout;
    change({positions:{...ref.current.positions,[layout]:{...ref.current.positions[layout],...values}}});
  }
  function styling(id:string,patch:Partial<Style>){
    const previous=ref.current.styles[id]??{};
    if(Object.entries(patch).every(([key,value])=>previous[key as keyof Style]===value))return;
    const styles={...ref.current.styles,[id]:{...previous,...patch}};
    if(patch.locked&&boxes[id]){
      const layout=ref.current.preferences.layout,{x,y}=boxes[id];
      change({styles,positions:{...ref.current.positions,[layout]:{...ref.current.positions[layout],[id]:{x,y}}}});
    }else change({styles});
  }
  function align(axis:'x'|'y',spread=false){
    const ids=selection.filter(id=>boxes[id]&&!ref.current.styles[id]?.locked).sort((a,b)=>boxes[a][axis]-boxes[b][axis]);
    if(ids.length<(spread?3:2))return;
    const first=boxes[ids[0]][axis],last=boxes[ids.at(-1)!][axis];
    move(Object.fromEntries(ids.map((id,index)=>{
      const {x,y}=boxes[id];return [id,{x,y,[axis]:spread?first+(last-first)*index/(ids.length-1):first}];
    })));
  }
  function edit(id:string,inline=false){
    setSelection([id]);setMenu(null);
    if(inline)setInlineTitle(byID.get(id)?.record.title??'');
    setDialog({type:inline?'inline':'edit',id});
  }
  async function taskChange(node:Node,args:object){
    const token=await api.mutate<string>('roadmap_task_change',{identifier:node.record.id,...args});
    history({apply:forward=>api.mutate('roadmap_replay',{token,redo:forward})});
  }
  async function save(node:Node,values:Record<string,unknown>){
    if(node.type==='task'){await taskChange(node,{values});return;}
    const operation=node.type==='project'&&project?'save_project':'roadmap';
    const identifier=node.type==='project'?(project??id):node.record.id;
    const phase=node.type==='phase';
    const saveFields=async(values:Record<string,unknown>)=>api.mutate(operation,{identifier,values,phase});
    const before=Object.fromEntries(Object.keys(values).map(key=>[key,node.record[key as keyof typeof node.record]]));
    await saveFields(values);
    history({apply:async forward=>{
      const current=(await call<Graph>('roadmap_graph',{identifier:id})).nodes.find(n=>n.id===node.id);
      if(!current||Object.entries(forward?before:values).some(([key,value])=>String(current.record[key as keyof typeof current.record]??'')!==String(value??'')))
        throw new Error('This node changed since the action was recorded.');
      await saveFields(forward?values:before);
    }});
  }
  function complete(node:Node){
    if(node.type!=='task'||!node.total)return;
    setMenu(null);
    if(hasChildren.has(node.id)){setDialog({type:'complete',id:node.id});return;}
    void taskChange(node,{done:node.record.status!=='Completed'}).catch(report);
  }
  function time(node:Node){
    setMenu(null);
    if(node.type==='task'&&timer.task_id===node.record.id&&timer.state==='running'){
      void api.mutate('timer',{action:'pause'}).catch(report);return;
    }
    setDialog({type:'time',id:node.id});
  }
  function hide(ids:string[]){
    const additions=ids.filter(key=>key!=='root');
    if(additions.length){change({hidden:[...new Set([...state.hidden,...additions])]});clear();}
    setMenu(null);
  }
  function add(parent:string,phase=false){setMenu(null);setDialog({type:'add',parent,phase});}
  async function createNode(parent:string,phase:boolean,title:string){
    const {key,token}=await send<{key:string;token:string}>('create_node',{parent,phase,title});
    canvasCreation([key],parent,token);
    nextPaint(()=>controls.current?.center(key));
  }
  function canvasCreation(ids:string[],parent:string,token:string){
    change({collapsed:ref.current.collapsed.filter(key=>key!==parent)},false);
    setSelection(ids);
    history({apply:async forward=>{
      await api.mutate('roadmap_replay_creation',{token,redo:forward});
      setSelection(forward?ids:[parent]);
    }});
  }
  async function reparent(node:Node,parent:string){
    const to=byID.get(parent);
    if(!to)throw new Error('Choose a parent.');
    await taskChange(node,{values:{phase_id:to.type==='phase'?to.record.id:to.record.phase_id??null,
      parent_id:to.type==='task'?to.record.id:null,roadmap_id:to.type==='project'?(project?null:id):to.record.roadmap_id,project_id:project}});
    change({collapsed:ref.current.collapsed.filter(key=>key!==parent)},false);
  }
  function reorder(node:Node,offset:number){
    if(node.type==='phase')void send('phase_move',{phase_id:node.record.id,offset}).catch(report);
    if(node.type==='task')void api.mutate('task',{action:'move',identifier:node.record.id,offset}).catch(report);
    setMenu(null);
  }
  async function dependency(edge:Dependency,remove=false){
    const {source,target}=edge;
    const before=await send<{kind:Dependency['kind'];enforce:boolean}|null>('dependency',{...edge,remove});
    const after=remove?null:{kind:edge.kind,enforce:edge.enforce};
    history({apply:async forward=>{
      const result=forward?after:before;
      await send('dependency',{source,target,...result,remove:!result,expected:{value:forward?before:after}});
    }});
  }
  function relation(source:string,target:string,remove=false){
    if(!source||!target||source===target)throw new Error('Choose two different nodes.');
    const list=ref.current.relations.filter(e=>e.source!==source||e.target!==target);
    change({relations:remove?list:[...list,{source,target}]});
  }
  function selectedDocument(ids:string[]){
    const chosen=new Set<string>();
    for(const id of ids.filter(id=>id!=='root'))for(const item of members(graph.nodes,id))chosen.add(item);
    return chosen.size?exportDocument(graph,graph.nodes.filter(n=>chosen.has(n.id)),state,true):null;
  }
  async function copy(ids=selection){
    const doc=selectedDocument(ids);
    if(!doc)return;
    internalClipboard=doc;
    try{await navigator.clipboard.writeText(JSON.stringify(exportDocument(graph,graph.nodes.filter(n=>doc.nodes.some(d=>d.id===n.id)),state)));}
    catch{/* The workspace clipboard remains available. */}
    api.notify('Nodes copied');
  }
  async function paste(parent=picked?.id??'root',copyDoc?:RoadmapDocument){
    let doc=copyDoc??internalClipboard??undefined;
    if(!doc){
      try{const raw=JSON.parse(await navigator.clipboard.readText());if(raw?.format==='toodle-roadmap')doc=raw;}
      catch{/* The operating system clipboard may contain another format. */}
    }
    if(!doc)return;
    const {mapping,token}=await send<{mapping:Record<string,string>;token:string}>('paste',{document:doc,parent});
    const ids=Object.values(mapping),styles={...ref.current.styles};
    for(const [old,id] of Object.entries(mapping))if(doc.canvas?.styles[old])styles[id]={...doc.canvas.styles[old],locked:false};
    change({styles},false);canvasCreation(ids,parent,token);fit(ids);
  }
  function duplicate(node?:Node){
    const ids=node?[node.id]:selection,doc=selectedDocument(ids);
    if(doc)void paste((node??byID.get(ids[0]))?.parent??'root',doc).catch(report);
    setMenu(null);
  }
  async function duplicateView(){
    if(project!==null){await flush();p.openView(await send<number>('duplicate'));}
    else{
      const doc=exportDocument(graph,graph.nodes,state,true);
      doc.nodes=doc.nodes.map(n=>n.type==='project'?{...n,title:n.title+' (copy)'}:n);
      await p.onDuplicate(doc);
    }
  }
  const shortcuts=useRef<(event:KeyboardEvent)=>void>(()=>{});
  shortcuts.current=e=>{
    const target=e.target as HTMLElement;
    if(target?.closest('input,textarea,select,[contenteditable],dialog')||document.querySelector('dialog[open]'))return;
    const ctrl=e.ctrlKey||e.metaKey,key=e.key.toLowerCase();
    if(ctrl&&['z','y','s','c','v','d'].includes(key)){
      e.preventDefault();e.stopPropagation();
      if(key==='z'||key==='y')void replay(e.shiftKey||key==='y');
      if(key==='s')void flush();
      if(key==='c')void copy().catch(report);
      if(key==='v')void paste().catch(report);
      if(key==='d')duplicate();
    }else if(key==='delete'&&selection.length){e.preventDefault();hide(selection);}
    else if(key==='escape'){clear();setMenu(null);setTool('select');}
    else if(key==='f2'&&picked){e.preventDefault();edit(picked.id,true);}
  };
  useEffect(()=>{
    const handle=(event:KeyboardEvent)=>shortcuts.current(event);
    window.addEventListener('keydown',handle,true);
    return ()=>window.removeEventListener('keydown',handle,true);
  },[]);
  useEffect(()=>{if(!graph.state.viewport)fit();},[]);
  useEffect(()=>{
    if(!menu)return;
    const dismiss=(e:MouseEvent)=>{if(!(e.target as Element).closest('.rm-context'))setMenu(null);};
    window.addEventListener('click',dismiss);
    return ()=>window.removeEventListener('click',dismiss);
  },[menu]);
  const contextNode=menu?byID.get(menu.id):undefined;
  const dialogNode=dialog&&'id' in dialog?byID.get(dialog.id):undefined;
  const path:Node[]=[];
  let crumb=focus?byID.get(focus):picked;
  while(crumb){path.unshift(crumb);crumb=crumb.parent?byID.get(crumb.parent):undefined;}
  const close=()=>setDialog(null);
  const size=16;

  return <div ref={workspace} className="rm-frame">
    <div className="rm-toolbar" role="toolbar" aria-label="Roadmap editing">
      <div className="rm-group">
        <Tool label="Toggle library" aria-pressed={pref.library} onClick={()=>toggleOption('library')}><PanelLeft size={size}/></Tool>
        <Tool label="Show outline" aria-pressed={pref.outline} onClick={()=>toggleOption('outline')}><ListTree size={size}/></Tool>
      </div><div className="rm-group">
        <Tool label="Select" aria-pressed={tool==='select'} onClick={()=>{setTool('select');setSource(null);}}><MousePointer2 size={size}/></Tool>
        <Tool label="Pan" aria-pressed={tool==='pan'} onClick={()=>{setTool('pan');setSource(null);}}><Move size={size}/></Tool>
        <Tool label="Add node" onClick={()=>add(picked?.id??'root',!picked||picked.type==='project')}><Plus size={size}/></Tool>
        <Tool label="Connect nodes" aria-pressed={tool==='connect'} onClick={()=>{setTool(tool==='connect'?'select':'connect');setSource(null);}}><GitBranch size={size}/></Tool>
      </div><div className="rm-group">
        <Tool label="Undo (Ctrl+Z)" disabled={!undo.current.length} onClick={()=>void replay()}><Undo2 size={size}/></Tool>
        <Tool label="Redo (Ctrl+Shift+Z)" disabled={!redo.current.length} onClick={()=>void replay(true)}><Redo2 size={size}/></Tool>
      </div><div className="rm-group">
        <Tool label="Zoom out" onClick={()=>zoom(.8)}><Minus size={size}/></Tool>
        <Tool label="Reset zoom" onClick={()=>zoom(1,true)} className="rm-zoom">{Math.round(state.viewport.zoom*100)}%</Tool>
        <Tool label="Zoom in" onClick={()=>zoom(1.25)}><Plus size={size}/></Tool>
        <Tool label="Fit roadmap to screen" onClick={()=>fit()}><Expand size={size}/></Tool>
      </div><div className="rm-group">
        <select aria-label="Layout" value={pref.layout} onChange={e=>{option({layout:e.target.value as Layout});fit();}}>
          {Object.entries(modes).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select>
        <Tool label="Smart auto-layout" onClick={smart}><Layers3 size={size}/></Tool>
        <Tool label="Toggle grid" aria-pressed={pref.grid} onClick={()=>toggleOption('grid')}><Grid3X3 size={size}/></Tool>
        <Tool label="Snap to grid" aria-pressed={pref.snap} onClick={()=>toggleOption('snap')}><span className="rm-snap-icon">⌗</span></Tool>
      </div><div className="rm-group">
        <Tool label="Focus on selected branch" aria-pressed={!!focus} onClick={()=>branch(focus?null:picked?.id??'root')}><Focus size={size}/></Tool>
        <Tool label="Canvas options" onClick={()=>setDialog({type:'settings'})}><Settings2 size={size}/></Tool>
        <Tool label="Export roadmap" onClick={()=>setDialog({type:'export'})}><Download size={size}/></Tool>
        <Tool label="Toggle properties" aria-pressed={pref.inspector} onClick={()=>toggleOption('inspector')}><PanelRight size={size}/></Tool>
      </div>
      <button type="button" className="rm-save-state" data-failed={status==='Save failed'} onClick={()=>void flush()} aria-live="polite"><span/> {status}</button>
    </div>
    <div className="rm-workarea" data-library={pref.library} data-inspector={pref.inspector}
      style={{'--rm-inspector-width':pref.inspectorWidth+'px'} as CSSProperties}>
      {pref.library&&p.library}
      <div className="rm-center">
        <div className="rm-canvas-bar">
          <div className="rm-canvas-title" title={root.record.title}><GitBranch size={17}/><strong>{root.record.title}</strong></div>
          <div className="rm-canvas-actions">
            <div className="rm-node-search"><label className="rm-search"><Search size={15}/><input aria-label="Search roadmap nodes"
              placeholder="Search nodes" value={query} onChange={e=>setQuery(e.target.value)}
              onKeyDown={e=>{if(e.key==='Enter'&&results[0])locate(results[0].id);if(e.key==='Escape')setQuery('');}}/></label>
              {!!query&&<div className="rm-search-results">{results.map(n=><button key={n.id} type="button" onClick={()=>locate(n.id)}>
                {n.record.title}<small>{n.type}</small></button>)}{!results.length&&<p>No matching nodes</p>}</div>}</div>
            <select aria-label="Filter visible tasks" value={filter} onChange={e=>{setFilter(e.target.value);setFocus(null);fit();}}>
              <option value="">All tasks</option>{filters.map(f=><option key={f}>{f}</option>)}</select>
            <details className="rm-menu-dropdown"><summary title="Roadmap actions" aria-label="Roadmap actions">⋯</summary><div>
              <Button onClick={()=>setDialog({type:'rename'})}>Rename view</Button>
              <Button onClick={()=>void duplicateView().catch(report)}>Duplicate roadmap</Button>
              <Button onClick={()=>setDialog({type:'template'})}>Save as template</Button>
              {project===null&&<Button onClick={p.onLink}>Link to project</Button>}
              <Button onClick={()=>void send('archive',{archived:!active?.archived}).catch(report)}><Archive size={14}/> {active?.archived?'Restore view':'Archive view'}</Button>
              <Button onClick={p.onImport}>Import a roadmap</Button>
            </div></details>
          </div>
        </div>
        <div className="rm-crumbs" aria-label="Roadmap breadcrumbs">
          <div>{path.map((n,i)=><span key={n.id}>{i>0&&<ChevronRight size={12}/>}<button type="button" onClick={()=>focus?branch(n.id):locate(n.id)}>{n.record.title}</button></span>)}</div>
          {(focus||filter)&&<Button onClick={()=>{setFocus(null);setFilter('');fit();}}><X size={13}/> Exit focus</Button>}
          {tool==='connect'&&<small>{source?'Choose a destination node':'Choose a source node'}</small>}
        </div>
        <div className="rm-canvas-wrap">
          {pref.outline&&<aside className="rm-outline" aria-label="Accessible roadmap outline">
            <header><strong>Outline</strong><Tool label="Close outline" onClick={()=>toggleOption('outline')}><X size={15}/></Tool></header>
            <ul>{shown.slice(0,outlineLimit).map(n=><li key={n.id} style={{paddingLeft:Math.max(0,(n.depth-shown[0].depth)*13)}}>
              {hasChildren.has(n.id)&&<button className="rm-node-action" type="button" aria-label={(state.collapsed.includes(n.id)?'Expand ':'Collapse ')+n.record.title}
                aria-expanded={!state.collapsed.includes(n.id)} onClick={()=>toggle(n.id)}>{state.collapsed.includes(n.id)?<ChevronRight size={14}/>:<ChevronDown size={14}/>}</button>}
              <button type="button" className={selection.includes(n.id)?'active':''} onClick={()=>locate(n.id)}>{n.record.title}</button>
            </li>)}</ul>{shown.length>outlineLimit&&<Button onClick={()=>setOutlineLimit(outlineLimit+150)}>Show more</Button>}
          </aside>}
          <RoadmapCanvas controls={controls} nodes={shown} boxes={boxes} state={state} dependencies={graph.dependencies} selection={selection} source={source}
            mode={tool} timer={timer} select={setSelection} click={choose} expand={node=>{setSelection([node]);toggle(node);}}
            edit={node=>edit(node,true)} context={(id,x,y)=>{setSelection([id]);setMenu({id,x,y});}} complete={complete} time={time}
            resize={(id,width,height)=>styling(id,{width,height})} move={move} viewport={viewport} hasChildren={hasChildren} drop={p.onDrop}/>
          {dialog?.type==='inline'&&dialogNode&&<form className="rm-inline-edit rm-overlay" onSubmit={e=>{
            e.preventDefault();void save(dialogNode,{title:inlineTitle.trim()}).then(close).catch(report);
          }}><input autoFocus aria-label="Node title" value={inlineTitle} required onFocus={e=>e.currentTarget.select()}
            onKeyDown={e=>{if(e.key==='Escape')close();}} onChange={e=>setInlineTitle(e.target.value)}/>
            <Tool type="submit" label="Save title"><Check size={17}/></Tool><Tool label="Cancel title edit" onClick={close}><X size={17}/></Tool></form>}
        </div>
        <footer className="rm-canvas-bottom">
          <span>{shown.length} nodes <i/> {root.completed}/{root.total} tasks complete</span>
          <span className="rm-line-key"><i/> Hierarchy <i/> Dependency <i/> Relationship</span>
          <button type="button" onClick={()=>setDialog({type:'settings'})}>Canvas options <ArrowRight size={13}/></button>
        </footer>
      </div>
      {pref.inspector&&<aside className="rm-inspector" aria-label="Node properties">
        <div className="rm-inspector-resize" title="Resize properties" onPointerDown={e=>{
          const handle=e.currentTarget,x=e.clientX,width=pref.inspectorWidth;
          handle.setPointerCapture(e.pointerId);
          const resize=(event:globalThis.PointerEvent)=>Math.min(560,Math.max(220,width+x-event.clientX));
          const move=(event:globalThis.PointerEvent)=>workspace.current?.style.setProperty('--rm-preview-width',resize(event)+'px');
          const end=(event:globalThis.PointerEvent)=>{
            handle.removeEventListener('pointermove',move);handle.removeEventListener('pointerup',end);handle.removeEventListener('pointercancel',end);
            workspace.current?.style.removeProperty('--rm-preview-width');
            option({inspectorWidth:resize(event)});
          };
          handle.addEventListener('pointermove',move);handle.addEventListener('pointerup',end);handle.addEventListener('pointercancel',end);
        }}/>
        <header className="rm-inspector-header"><Settings2 size={16}/><h2>Properties</h2><Tool label="Hide properties" onClick={()=>toggleOption('inspector')}><X size={15}/></Tool></header>
        {picked?<NodeProperties node={picked} parent={picked.parent?byID.get(picked.parent):undefined} box={boxes[picked.id]}
          style={state.styles[picked.id]} save={values=>save(picked,values)} styleChange={style=>styling(picked.id,style)} reset={()=>{
            const styles={...state.styles};delete styles[picked.id];change({styles});
          }} dependencyRows={<DependencyRows edges={graph.dependencies} nodes={graph.nodes} node={picked}
          add={()=>setDialog({type:'dependency',edge:{target:picked.id}})} edit={edge=>setDialog({type:'dependency',edge})}
          remove={edge=>void dependency(edge,true).catch(report)}/>}>
          <Button onClick={()=>edit(picked.id)}><Pencil size={14}/> Edit</Button>
          <Button onClick={()=>add(picked.id,picked.type==='project')}><Plus size={14}/> Add child</Button>
          <Button onClick={()=>branch(picked.id)}><Focus size={14}/> Focus branch</Button>
          {project!==null&&<Button onClick={()=>p.openProject(project)}>Open in Projects</Button>}
          {picked.type==='task'&&<Button onClick={()=>complete(picked)}><Check size={14}/> {picked.record.status==='Completed'?'Reopen':'Complete'}</Button>}
          {!active?.muted&&!active?.project_archived&&<Button onClick={()=>time(picked)}><Clock3 size={14}/> Time</Button>}
        </NodeProperties>:<p className="rm-inspector-empty">Select a node to view its properties.</p>}
      </aside>}
    </div>
    {menu&&contextNode&&<div className="rm-context" role="menu" aria-label="Node actions" style={{left:Math.min(menu.x,window.innerWidth-210),top:Math.max(8,Math.min(menu.y,window.innerHeight-435))}}>
      <Button role="menuitem" onClick={()=>edit(contextNode.id,true)}>Edit title</Button>
      <Button role="menuitem" onClick={()=>add(contextNode.id,contextNode.type==='project')}>Add child</Button>
      {contextNode.parent&&<><Button role="menuitem" onClick={()=>add(contextNode.parent!,contextNode.type==='phase')}>Add sibling</Button>
        <Button role="menuitem" onClick={()=>duplicate(contextNode)}>Duplicate</Button>
        <Button role="menuitem" onClick={()=>{setMenu(null);void copy([contextNode.id]).catch(report);}}><Copy size={14}/> Copy node</Button></>}
      <Button role="menuitem" onClick={()=>{setMenu(null);void paste(contextNode.id).catch(report);}}>Paste into node</Button>
      <Button role="menuitem" onClick={()=>{setMenu(null);option({inspector:true});nextPaint(()=>workspace.current?.querySelector('.rm-properties-body details:last-of-type')?.setAttribute('open',''));}}>Change color or icon</Button>
      <Button role="menuitem" onClick={()=>time(contextNode)}>Time tracking</Button>
      {contextNode.type==='task'&&<><Button role="menuitem" onClick={()=>complete(contextNode)}>Toggle completion</Button>
        <Button role="menuitem" onClick={()=>{setMenu(null);setDialog({type:'dependency',edge:{source:contextNode.id}});}}>Add dependency</Button>
        <Button role="menuitem" onClick={()=>{setMenu(null);setDialog({type:'move',id:contextNode.id});}}>Change parent</Button></>}
      <Button role="menuitem" onClick={()=>edit(contextNode.id)}>Set deadline</Button>
      <Button role="menuitem" onClick={()=>branch(contextNode.id)}>Focus branch</Button>
      <Button role="menuitem" onClick={()=>{styling(contextNode.id,{locked:!state.styles[contextNode.id]?.locked});setMenu(null);}}>
        {state.styles[contextNode.id]?.locked?'Unlock':'Lock'} position</Button>
      {contextNode.type!=='project'&&<><div className="rm-dialog-actions">
        <Tool label="Move earlier" onClick={()=>reorder(contextNode,-1)}><ArrowUp size={14}/></Tool>
        <Tool label="Move later" onClick={()=>reorder(contextNode,1)}><ArrowDown size={14}/></Tool></div>
        <Button role="menuitem" onClick={()=>hide([contextNode.id])}>Hide on this canvas</Button>
        <Button role="menuitem" className="danger-text" onClick={()=>{setMenu(null);setDialog({type:'delete',id:contextNode.id});}}>Delete underlying {contextNode.type}</Button></>}
    </div>}

    {dialog?.type==='export'&&<RoadmapExport graph={graph} state={state} visible={shown} boxes={boxes} selection={selection} close={close} done={api.notify}/>}
    {dialog?.type==='edit'&&dialogNode&&<Modal title={'Edit '+dialogNode.record.title} onClose={close}><div className="form-body">
      <NodeEditor node={dialogNode} save={values=>save(dialogNode,values)} close={close}/>
      {dialogNode.type==='task'&&<Button onClick={()=>{close();api.onTask(dialogNode.record);}}>Open full task editor</Button>}
    </div></Modal>}
    {dialog?.type==='time'&&dialogNode&&<RoadmapTime node={dialogNode} timer={timer} data={data} mutate={api.mutate} close={close}/>}
    {dialog?.type==='complete'&&dialogNode&&<FormDialog title="Update the whole branch?" label="Update tasks" close={close}
      submit={()=>taskChange(dialogNode,{done:dialogNode.record.status!=='Completed'})}>
      <p>This changes completion for the actionable tasks under {dialogNode.record.title}.</p></FormDialog>}
    {dialog?.type==='delete'&&dialogNode&&<FormDialog title={'Delete '+dialogNode.record.title+'?'} label="Delete underlying records" close={close}
      submit={async()=>{
        if(dialogNode.type==='phase')await send('phase_delete',{phase_id:dialogNode.record.id});
        else await api.mutate('task',{action:'delete',identifier:dialogNode.record.id});
        setSelection(['root']);
      }}><p>The {dialogNode.type} and its descendants will be removed from every linked Toodle view. Toodle creates a backup first.</p></FormDialog>}
    {dialog?.type==='move'&&dialogNode&&<FormDialog title="Change task parent" label="Move task" close={close}
      submit={values=>reparent(dialogNode,String(values.parent))}>
      <Field label="Parent"><select name="parent" required defaultValue={dialogNode.parent??'root'}>{(()=>{
        const descendants=members(graph.nodes,dialogNode.id);
        return graph.nodes.filter(n=>!descendants.has(n.id)&&!n.record.recurring).map(n=><option key={n.id} value={n.id}>{n.record.title}</option>);
      })()}</select></Field></FormDialog>}
    {dialog?.type==='add'&&<FormDialog title="Add node" label="Create node" close={close}
      submit={async values=>createNode(dialog.parent,dialog.parent==='root'?values.kind==='phase':dialog.phase,String(values.title))}>
      {dialog.parent==='root'&&<Field label="Node type"><select name="kind" defaultValue={dialog.phase?'phase':'task'}>
        <option value="phase">Phase</option><option value="task">Main task</option></select></Field>}
      <Field label="Title"><input name="title" autoFocus required/></Field></FormDialog>}
    {dialog?.type==='dependency'&&(dialog.relation?<FormDialog title="Connect these nodes?" label="Add relationship" close={close}
      submit={async()=>relation(dialog.edge.source!,dialog.edge.target!)}><p>An informational relationship will appear on this canvas.</p></FormDialog>:
      <DependencyDialog edge={dialog.edge} nodes={graph.nodes} close={close} save={dependency} related={relation} editing={!!dialog.edge.kind}/>)}
    {dialog?.type==='rename'&&<FormDialog title="Rename roadmap view" label="Save name" close={close}
      submit={async values=>{await send('rename',{title:values.title});}}><Field label="View name">
        <input name="title" required autoFocus defaultValue={active?.title??graph.roadmap.title}/></Field></FormDialog>}
    {dialog?.type==='template'&&<FormDialog title="Save as reusable template" label="Save template" close={close}
      submit={async values=>{
        const doc=exportDocument(graph,graph.nodes,state,!!values.notes);
        doc.nodes=doc.nodes.map(n=>({...n,status:'Not Started',actual_minutes:0,actual_on:'',completed_on:''}));
        await send('template',{title:values.title,document:doc});api.notify('Template saved');
      }}><Field label="Template name"><input name="title" required autoFocus defaultValue={active?.title??graph.roadmap.title}/></Field>
      <label className="check-label"><input type="checkbox" name="notes"/> Include notes and links in the template</label></FormDialog>}
    {dialog?.type==='settings'&&<Modal title="Canvas options" onClose={close}><div className="form-body rm-settings-dialog">
      <div className="rm-form-pair">
        {([['grid','Show grid'],['snap','Snap to grid'],['minimap','Show minimap'],['compact','Compact nodes'],['wheelZoom','Mouse wheel zoom'],
          ['outline','Show outline']] as const).map(([key,label])=><label className="check-label" key={key}>
            <input type="checkbox" checked={pref[key]} onChange={()=>toggleOption(key)}/>{label}</label>)}
      </div>
      <div className="rm-form-pair">{(['gapX','gapY'] as const).map((key,i)=><Field key={key} label={i?'Vertical spacing':'Horizontal spacing'}>
        <input type="number" min="20" max="300" defaultValue={pref[key]} onBlur={e=>option({[key]:Math.min(300,Math.max(20,+e.target.value))})}/></Field>)}</div>
      <Field label="Connection style"><select value={pref.arrow} onChange={e=>option({arrow:e.target.value as Preferences['arrow']})}>
        <option value="curve">Curved</option><option value="straight">Straight</option></select></Field>
      <div className="rm-dialog-actions">
        <Button onClick={()=>{collapse([...hasChildren],true);fit();}}>Expand all</Button>
        <Button onClick={()=>{collapse([...hasChildren].filter(key=>key!=='root'),false);fit();}}>Collapse all phases</Button>
        <Button disabled={!picked} onClick={()=>{collapse([...members(graph.nodes,picked!.id)],true);fit();}}>Expand selected branch</Button>
        <Button disabled={!picked} onClick={()=>collapse([...members(graph.nodes,picked!.id)],false)}>Collapse selected branch</Button>
        <Button disabled={!selection.length} onClick={()=>fit(selection)}>Fit selection</Button>
        <Button disabled={!state.hidden.length} onClick={()=>change({hidden:[]})}>Restore hidden nodes</Button>
      </div>
      <div className="rm-inline"><select aria-label="Hierarchy depth" value={level} onChange={e=>setLevel(e.target.value)}>
        <option value="0">Project</option><option value="1">Phases</option><option value="2">Main tasks</option><option value="3">Subtasks</option><option value="4">All levels</option></select>
        <Button onClick={()=>{change({collapsed:graph.nodes.filter(n=>hasChildren.has(n.id)&&n.depth>=+level).map(n=>n.id)});fit();}}>Expand to level</Button></div>
      <div className="rm-dialog-actions"><Button disabled={selection.length<2} onClick={()=>align('x')}>Align left</Button>
        <Button disabled={selection.length<2} onClick={()=>align('y')}>Align top</Button>
        <Button disabled={selection.length<3} onClick={()=>align('x',true)}>Distribute horizontally</Button>
        <Button disabled={selection.length<3} onClick={()=>align('y',true)}>Distribute vertically</Button></div>
      {!!state.relations.length&&<details><summary>Informational connections</summary>{state.relations.map(e=><div className="rm-dialog-actions" key={e.source+e.target}>
        <span>{byID.get(e.source)?.record.title} → {byID.get(e.target)?.record.title}</span>
        <Button onClick={()=>relation(e.source,e.target,true)}><Trash2 size={14}/> Remove</Button></div>)}</details>}
    </div><footer><Button className="primary" onClick={close}>Done</Button></footer></Modal>}
  </div>;
}
