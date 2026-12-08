import { useEffect, useRef, useState, type ReactNode } from 'react';
import { GitBranch, Layers3, LibraryBig, Maximize, PanelLeft, Plus, Search, Upload, X } from 'lucide-react';
import { call, type Task, type Timer, type Workspace } from '../data';
import { read, type Mutate } from '../Editors';
import { Button, Field, Modal } from '../ui';
import RoadmapImport, { droppedSource, emptyDocument, message, type ImportSource } from './RoadmapImport';
import RoadmapView from './RoadmapView';
import type { Graph, Roadmap, RoadmapDocument } from './model';
import './roadmap.css';

export type Actions={mutate:Mutate;notify:(message:string)=>void;onTask:(task:Task)=>void};
type Props={data:Workspace;timer:Timer;actions:Actions;view?:number;openProject:(id:number)=>void};
type Create='blank'|'existing'|'project'|'template'|'link';
type Templates={builtins:string[];saved:{id:number;title:string;document:RoadmapDocument}[]};
export function Tool({label,children,...props}:React.ComponentProps<typeof Button>&{label:string}){
  return <Button {...props} className={'rm-tool '+(props.className??'')} title={label} aria-label={label}>{children}</Button>;
}
export function FormDialog({title,label,submit,close,children}:{title:string;label:string;submit:(data:Record<string,FormDataEntryValue>)=>Promise<void>;
  close:()=>void;children:ReactNode}){
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  return <Modal title={title} onClose={close}><form onSubmit={async e=>{
    const values=read(e);setBusy(true);setError('');
    try{await submit(values);close();}catch(reason){setError(message(reason));}finally{setBusy(false);}
  }}><div className="form-body">{children}{error&&<p className="rm-error" role="alert">{error}</p>}</div>
    <footer><Button onClick={close}>Cancel</Button><Button className="primary" type="submit" disabled={busy}>{label}</Button></footer></form></Modal>;
}
function CreateView({kind,data,close,create,preview}:{kind:Create;data:Workspace;close:()=>void;
  create:(action:string,values:Record<string,unknown>)=>Promise<void>;preview:(doc:RoadmapDocument)=>void}){
  const [templates,setTemplates]=useState<Templates>();
  const [error,setError]=useState('');
  useEffect(()=>{if(kind==='template')void call<Templates>('roadmap_templates').then(setTemplates).catch(reason=>setError(message(reason)));},[kind]);
  const linked=kind==='existing'||kind==='link';
  const titles={blank:'New standalone roadmap',existing:'New view of a project',project:'New project and roadmap',template:'Roadmap templates',link:'Link roadmap to a project'};
  return <FormDialog title={titles[kind]} label={kind==='template'?'Edit template':'Save roadmap'} close={close} submit={async form=>{
    const title=String(form.title??'').trim();
    if(kind==='template'){
      const selected=String(form.template);
      const doc=selected.startsWith('custom:')?templates!.saved.find(t=>'custom:'+t.id===selected)!.document:
        await call<RoadmapDocument>('roadmap_templates',{name:selected});
      preview({...doc,nodes:doc.nodes.map(n=>n.type==='project'&&title?{...n,title}:n)});return;
    }
    if(kind==='link')await create('link',{project_id:Number(form.project)});
    else if(kind==='project')await create('project',{title});
    else await create('create',{title,project_id:linked?Number(form.project):null});
  }}>
    {linked&&<Field label="Project"><select required name="project" defaultValue=""><option value="">Select a project</option>
      {data.projects.map(p=><option key={p.id} value={p.id}>{p.title}{p.is_muted?' (muted)':''}</option>)}</select></Field>}
    {kind==='template'&&<Field label="Template"><select name="template" required defaultValue=""><option value="">Select a template</option>
      {templates?.builtins.map(name=><option key={name}>{name}</option>)}
      {templates?.saved.map(t=><option key={t.id} value={'custom:'+t.id}>{t.title}</option>)}</select></Field>}
    {kind!=='link'&&<Field label={kind==='existing'?'View name (optional)':'Roadmap name'}><input name="title" autoFocus required={kind==='project'||kind==='blank'}/></Field>}
    {error&&<p className="rm-error" role="alert">{error}</p>}
  </FormDialog>;
}
function RoadmapLibrary({roadmaps,tab,setTab,selected,choose,onCreate,onImport}:{roadmaps:Roadmap[];tab:string;
  setTab:(tab:string)=>void;selected:number|null;choose:(id:number)=>void;onCreate:(kind:Create)=>void;onImport:()=>void}){
  const [query,setQuery]=useState('');
  const shown=roadmaps.filter(r=>{
    if(query&&!(r.title+' '+r.project_title).toLowerCase().includes(query.toLowerCase()))return false;
    if(tab==='Archived')return r.archived||r.project_archived;
    if(tab==='Muted')return !r.archived&&!r.project_archived&&r.muted;
    return !r.archived&&!r.project_archived&&!r.muted&&(tab==='Active'?r.project_id!==null:tab==='Standalone'?r.project_id===null:true);
  });
  return <aside className="rm-library" aria-label="Roadmap library">
    <div className="rm-library-heading"><LibraryBig size={16}/><h2>Library</h2><Tool label="Create blank roadmap" onClick={()=>onCreate('blank')}><Plus size={16}/></Tool></div>
    <label className="rm-search"><Search size={15}/><input placeholder="Find a roadmap" aria-label="Find a roadmap" value={query} onChange={e=>setQuery(e.target.value)}/></label>
    <div className="rm-library-filter"><select aria-label="Filter roadmap library" value={tab} onChange={e=>setTab(e.target.value)}>
      {['All roadmaps','Active','Standalone','Muted','Archived'].map(key=><option key={key}>{key}</option>)}</select><small>{shown.length}</small></div>
    <div className="rm-library-list">{shown.map(r=><button key={r.id} type="button" className={r.id===selected?'active':''}
      onClick={()=>choose(r.id)} aria-current={r.id===selected?'true':undefined} title={r.title}>
      <span className="rm-library-icon">{r.project_id?<GitBranch size={15}/>:<Layers3 size={15}/>}</span>
      <span><strong>{r.title}</strong><small>{r.project_id?(r.project_title===r.title?'Project roadmap':r.project_title):'Standalone'}</small></span></button>)}
      {!shown.length&&<p className="muted">No roadmaps in this view.</p>}</div>
    <div className="rm-library-actions">
      <Button onClick={()=>onCreate('existing')}><GitBranch size={15}/> From a project</Button>
      <Button onClick={()=>onCreate('project')}><Plus size={15}/> New project</Button>
      <Button onClick={()=>onCreate('template')}><Layers3 size={15}/> Templates</Button>
      <Button onClick={onImport}><Upload size={15}/> Import roadmap</Button>
    </div>
  </aside>;
}
export default function RoadmapWorkspace({data,timer,actions,view,openProject}:Props){
  const roadmaps=data.roadmaps as Roadmap[];
  const find=(id?:number)=>roadmaps.find(r=>r.id===id);
  const initial=view?find(view):roadmaps.find(r=>!r.archived&&!r.project_archived&&!r.muted);
  const [selected,setSelected]=useState<number|null>(initial?.id??null);
  const [tab,setTab]=useState(initial?.archived||initial?.project_archived?'Archived':initial?.muted?'Muted':'All roadmaps');
  const [graph,setGraph]=useState<Graph>();
  const [error,setError]=useState('');
  const [create,setCreate]=useState<Create|null>(null);
  const [importing,setImporting]=useState<ImportSource|null>(null);
  const [openLibrary,setOpenLibrary]=useState(true);
  const [fullscreen,setFullscreen]=useState(false);
  const active=find(selected??undefined);
  const viewCache=useRef<(id:number)=>void>(()=>{});
  useEffect(()=>{
    if(!selected)return;
    let alive=true;
    call<Graph>('roadmap_graph',{identifier:selected}).then(value=>{if(alive){setGraph(value);setError('');}})
      .catch(reason=>{if(alive)setError(message(reason));});
    return ()=>{alive=false;};
  },[selected,data]);
  useEffect(()=>{
    viewCache.current=id=>{
      const next=find(id);
      setTab(next?.muted?'Muted':next?.archived||next?.project_archived?'Archived':'All roadmaps');
      setSelected(id);setError('');
    };
  });
  useEffect(()=>{
    if(!fullscreen)return;
    function exit(e:KeyboardEvent){if(e.key==='Escape'&&!document.querySelector('dialog[open]'))setFullscreen(false);}
    window.addEventListener('keydown',exit);
    return ()=>window.removeEventListener('keydown',exit);
  },[fullscreen]);
  async function commit(document:RoadmapDocument,target:string,existing:number|null,allow_repeat:boolean){
    const id=await actions.mutate<number>('roadmap_import',{document,target,existing,allow_repeat},'Roadmap saved');
    viewCache.current(id);setImporting(null);
  }
  async function onCreate(action:string,values:Record<string,unknown>){
    if(action==='project'){await commit(emptyDocument(String(values.title)),'project',null,true);return;}
    const id=await actions.mutate<number>('roadmap_command',{action,identifier:selected,values},'Roadmap saved');
    viewCache.current(id);
  }
  const onImport=()=>setImporting({});
  async function drop(file:File){
    try{setImporting(await droppedSource(file));}catch(reason){actions.notify(message(reason));}
  }
  const library=<RoadmapLibrary roadmaps={roadmaps} tab={tab} setTab={setTab} selected={selected}
    choose={id=>{setSelected(id);setError('');}} onCreate={setCreate} onImport={onImport}/>;
  return <section className={'rm-workspace'+(fullscreen?' rm-fullscreen':'')} aria-label="Roadmap Workspace">
    <header className="rm-workspace-header">
      <div className="rm-header-title"><span className="rm-header-icon"><GitBranch size={22}/></span>
        <div><h1>Roadmaps</h1><p>{active?.title??'Visual project planner'}</p></div></div>
      <div className="rm-workspace-actions"><Button onClick={onImport}><Upload size={15}/> Import</Button>
        <Button className="primary" onClick={()=>setCreate('blank')}><Plus size={16}/> New roadmap</Button>
        <Tool label={fullscreen?'Exit full screen':'Full screen'} onClick={()=>setFullscreen(!fullscreen)}>{fullscreen?<X size={17}/>:<Maximize size={17}/>}</Tool></div>
    </header>
    {graph&&graph.roadmap.id===selected&&!error?<RoadmapView key={selected} graph={graph} active={active}
      data={data} timer={timer} api={actions} openProject={openProject} library={library} onDrop={drop} openView={id=>viewCache.current(id)}
      onImport={onImport} onLink={()=>setCreate('link')} onDuplicate={doc=>commit(doc,'standalone',null,true)}/>:
      <div className="rm-empty-shell">{openLibrary&&library}<div className="rm-empty-workspace" onDragOver={e=>e.preventDefault()}
        onDrop={e=>{e.preventDefault();if(e.dataTransfer.files[0])void drop(e.dataTransfer.files[0]);}}>
        <Tool label="Toggle roadmap library" onClick={()=>setOpenLibrary(!openLibrary)}><PanelLeft size={18}/></Tool>
        <div><span className="rm-header-icon"><GitBranch size={28}/></span>
          <h2>{error?'Roadmap unavailable':selected?'Opening roadmap…':'Plan a project on the canvas'}</h2>
          <p>{error||(!selected?'Create a blank roadmap, use a template, or drop a roadmap file here.':'')}</p>
          {!selected&&<Button className="primary" onClick={()=>setCreate('blank')}><Plus size={16}/> New roadmap</Button>}</div>
      </div></div>}
    {create&&<CreateView kind={create} data={data} close={()=>setCreate(null)} create={onCreate}
      preview={doc=>setImporting({document:doc,template:true})}/>}
    {importing&&<RoadmapImport source={importing} projects={data.projects} close={()=>setImporting(null)} commit={commit}/>}
  </section>;
}
