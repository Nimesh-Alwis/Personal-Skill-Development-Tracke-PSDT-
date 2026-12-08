import { useEffect, useState } from 'react';
import { Download, FileUp, Plus, Trash2 } from 'lucide-react';
import { call, priorities, statuses, type Project } from '../data';
import { Button, Field, Modal } from '../ui';
import { arrange, dependencyTypes, initialState, showing, type Graph, type Node, type PreviewNode, type RoadmapDocument } from './model';

export type Table={headers:string[];rows:string[][];name?:string};
export type ImportSource={document?:RoadmapDocument;table?:Table;sheets?:Table[];template?:boolean};
export const message=(error:unknown)=>error instanceof Error?error.message:String(error);
const labels=['Project','Phase','Main Task','Subtask','Description','Priority','Status','Start Date','Deadline',
  'Estimated Hours','Estimated Minutes','Notes','Tags','Dependencies'];
const format={format:'toodle-roadmap',version:1} as const;
export const emptyDocument=(title:string):RoadmapDocument=>({...format,nodes:[{id:'root',type:'project',parent:null,title}],dependencies:[]});

export async function droppedSource(file:File){
  if(file.size>10*1024*1024)throw new Error('Choose a roadmap file smaller than 10 MB.');
  const data=await new Promise<string>((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(String(reader.result).split(',')[1]??'');
    reader.onerror=()=>reject(reader.error);
    reader.readAsDataURL(file);
  });
  return call<ImportSource>('roadmap_parse',{name:file.name,content:data});
}

function DiagramPreview({document}:{document:RoadmapDocument}){
  try{
    const byID=new Map(document.nodes.map(n=>[n.id,n]));
    const root=document.nodes.find(n=>n.type==='project');
    if(!root||document.nodes.length>300)return null;
    function depth(node:PreviewNode){
      let level=0,parent=node.parent;
      while(parent&&level<6){level++;parent=byID.get(parent)?.parent??null;}
      return level;
    }
    const nodes=document.nodes.map(n=>({...n,id:n.id===root.id?'root':n.id,parent:n.parent===root.id?'root':n.parent,
      depth:depth(n),record:{title:n.title}} as unknown as Node));
    const graph={nodes,state:{}} as Graph;
    const state=initialState(graph);
    const visible=showing(nodes,state,null,null);
    const boxes=arrange(visible,state,[]);
    const right=Math.max(1,...Object.values(boxes).map(b=>b.x+b.width));
    const bottom=Math.max(1,...Object.values(boxes).map(b=>b.y+b.height));
    return <svg className="rm-import-diagram" viewBox={'-15 -15 '+(right+30)+' '+(bottom+30)} role="img" aria-label="Project and phases preview">
      {visible.map(n=>{
        const b=boxes[n.id],a=n.parent?boxes[n.parent]:undefined;
        return <g key={n.id}>{a&&<path d={'M'+(a.x+a.width/2)+' '+(a.y+a.height)+' L'+(b.x+b.width/2)+' '+b.y}/>}
          <rect x={b.x} y={b.y} width={b.width} height={b.height} rx="14"/>
          <text x={b.x+15} y={b.y+b.height/2} fontSize="16">{n.record.title.slice(0,22)}</text></g>;
      })}
    </svg>;
  }catch{return null;}
}

export default function RoadmapImport({source,projects,close,commit}:{source:ImportSource;projects:Project[];close:()=>void;
  commit:(doc:RoadmapDocument,target:string,existing:number|null,repeat:boolean)=>Promise<void>}){
  const [input,setInput]=useState(source);
  const [sheet,setSheet]=useState(0);
  const [mapping,setMapping]=useState<Record<string,string>>({});
  const [doc,setDoc]=useState(source.document);
  const [outline,setOutline]=useState('');
  const [target,setTarget]=useState('standalone');
  const [existing,setExisting]=useState('');
  const [repeat,setRepeat]=useState(!!source.template);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [selected,setSelected]=useState('');
  const [query,setQuery]=useState('');
  const [limit,setLimit]=useState(120);
  const [counts,setCounts]=useState<Record<string,number>|null>(null);
  const [warnings,setWarnings]=useState<string[]>([]);
  const [example,setExample]=useState('md');
  const table=input.sheets?.[sheet]??input.table;
  const nodes=doc?.nodes??[];
  const picked=nodes.find(n=>n.id===selected);
  const root=nodes.find(n=>n.type==='project');
  const matched=nodes.filter(n=>n.title.toLowerCase().includes(query.toLowerCase()));
  useEffect(()=>{
    if(!doc)return;
    let live=true;
    setCounts(null);
    const id=window.setTimeout(()=>{
      call<{counts:Record<string,number>;warnings:string[]}>('roadmap_validate',{document:doc}).then(result=>{
        if(live){setCounts(result.counts);setWarnings(result.warnings);setError('');}
      }).catch(reason=>{if(live){setError(message(reason));setWarnings(doc.warnings??[]);}});
    },180);
    return ()=>{live=false;window.clearTimeout(id);};
  },[doc]);
  const replace=(next:RoadmapDocument)=>{setError('');setDoc(next);setSelected(next.nodes?.[0]?.id??'');};
  async function perform(work:()=>Promise<void>){
    setBusy(true);setError('');
    try{await work();}catch(reason){setError(message(reason));}finally{setBusy(false);}
  }
  function load(input:ImportSource){
    setInput(input);setDoc(undefined);setMapping({});setSheet(0);
    if(input.document)replace(input.document);
  }
  function patch(values:Partial<PreviewNode>){
    if(doc&&picked)setDoc({...doc,nodes:nodes.map(node=>node.id===picked.id?{...node,...values}:node)});
  }
  function remove(){
    if(!doc||!picked)return;
    const excluded=new Set([picked.id]);
    let size=0;
    while(size!==excluded.size){
      size=excluded.size;
      for(const n of nodes)if(n.parent&&excluded.has(n.parent))excluded.add(n.id);
    }
    setDoc({...doc,nodes:nodes.filter(n=>!excluded.has(n.id)),
      dependencies:doc.dependencies.filter(e=>!excluded.has(e.source)&&!excluded.has(e.target))});
    setSelected(root?.id??'');
  }
  const chosen=picked??root;
  return <Modal title="Import roadmap" onClose={close}>
    <div className="form-body rm-import-body" onDragOver={e=>{if(e.dataTransfer.types.includes('Files'))e.preventDefault();}}
      onDrop={e=>{e.preventDefault();const file=e.dataTransfer.files[0];if(file)void perform(async()=>load(await droppedSource(file)));}}>
      <div className="rm-dialog-actions"><Button disabled={busy} onClick={()=>void perform(async()=>{
        const next=await call<ImportSource|null>('file',{action:'roadmap_import'});if(next)load(next);
      })}><FileUp size={16}/> Choose file</Button>
        <div className="rm-inline"><select aria-label="Example file format" value={example} onChange={e=>setExample(e.target.value)}>
          {['md','txt','json','csv','xlsx'].map(ext=><option key={ext}>{ext}</option>)}</select>
          <Button disabled={busy} onClick={()=>void perform(async()=>{await call('file',{action:'roadmap_example',extension:example});})}><Download size={15}/> Example</Button></div></div>
      {!doc&&!table&&<><Field label="Paste Markdown, structured text, or JSON">
        <textarea rows={8} value={outline} onChange={e=>setOutline(e.target.value)} placeholder={'# Project\n## Phase\n### Main task\n- [ ] Subtask'}/>
        </Field><Button disabled={busy||!outline.trim()} onClick={()=>void perform(async()=>{const result=await call<ImportSource>('roadmap_parse',{outline});replace(result.document!);})}>Preview text</Button></>}
      {!!table&&<details open={!doc}>
        <summary>Column mapping</summary>
        {input.sheets&&input.sheets.length>1&&<Field label="Worksheet"><select value={sheet} onChange={e=>{setSheet(+e.target.value);setMapping({});setDoc(undefined);}}>
          {input.sheets.map((s,i)=><option key={i} value={i}>{s.name}</option>)}</select></Field>}
        <div className="rm-column-map">{table.headers.map((header,i)=><Field key={i} label={header||'Column '+(i+1)}>
          <select value={mapping[i]??labels.find(s=>s.toLowerCase()===header.toLowerCase())??''}
            onChange={e=>setMapping({...mapping,[i]:e.target.value})}>
            <option value="">Ignore</option>{labels.map(s=><option key={s}>{s}</option>)}</select></Field>)}</div>
        <Button disabled={busy} onClick={()=>void perform(async()=>{
          const result=await call<ImportSource>('roadmap_parse',{table,mapping});replace(result.document!);
        })}>Preview mapped rows</Button>
      </details>}
      {doc&&<><div className="rm-import-summary">
        <strong>{root?.title||'Untitled project'}</strong>{counts&&[
          ['phases','Phases'],['main','Main tasks'],['subtasks','Subtasks'],['completed','Completed'],
          ['pending','Pending'],['deadlines','Deadlines'],['dependencies','Dependencies'],['duplicates','Duplicates'],
        ].map(([key,label])=><span key={key}><b>{counts[key]??0}</b> {label}</span>)}
      </div>
      <details><summary>Diagram preview</summary><DiagramPreview document={doc}/></details>
      <div className="rm-import-edit">
        <div><input aria-label="Find preview nodes" placeholder="Find preview nodes" value={query} onChange={e=>{setQuery(e.target.value);setLimit(120);}}/>
          <div className="rm-import-tree" aria-label="Nodes in import preview">{matched.slice(0,limit).map(n=><button key={n.id} type="button"
            className={chosen?.id===n.id?'active':''} onClick={()=>setSelected(n.id)}>
            <small>{n.type}</small><span>{n.title||'Untitled node'}</span></button>)}
            {matched.length>limit&&<Button onClick={()=>setLimit(limit+120)}>Show more</Button>}</div>
        </div>
        {chosen&&<div className="rm-preview-editor" onFocus={()=>{if(!picked)setSelected(chosen.id);}}>
          <Field label="Title"><input value={chosen.title} onChange={e=>patch({title:e.target.value})}/></Field>
          {chosen.type!=='project'&&<><Field label="Type"><select value={chosen.type} onChange={e=>patch({type:e.target.value as PreviewNode['type']})}>
            <option value="phase">Phase</option><option value="task">Task</option></select></Field>
          <Field label="Parent"><select value={chosen.parent??''} onChange={e=>patch({parent:e.target.value})}>
            {!nodes.some(n=>n.id===chosen.parent)&&<option value={chosen.parent??''}>Choose a parent</option>}
            {nodes.filter(n=>n.id!==chosen.id&&(chosen.type!=='phase'||n.type==='project')).map(n=><option key={n.id} value={n.id}>{n.title}</option>)}</select></Field></>}
          {chosen.type==='task'&&<div className="rm-form-pair"><Field label="Status"><select value={chosen.status??'Not Started'} onChange={e=>patch({status:e.target.value})}>
            {chosen.status&&!statuses.includes(chosen.status)&&<option>{chosen.status}</option>}{statuses.map(s=><option key={s}>{s}</option>)}</select></Field>
            <Field label="Priority"><select value={chosen.priority??'Medium'} onChange={e=>patch({priority:e.target.value})}>
              {chosen.priority&&!priorities.includes(chosen.priority)&&<option>{chosen.priority}</option>}{priorities.map(s=><option key={s}>{s}</option>)}</select></Field></div>}
          <div className="rm-form-pair">{(['start_date','due_date'] as const).map(key=><Field key={key} label={key==='due_date'?'Deadline':'Start date'}><input
            placeholder="YYYY-MM-DD" value={chosen[key]??''} onChange={e=>patch({[key]:e.target.value})}/></Field>)}</div>
          <Field label="Estimated minutes"><input value={chosen.estimate_minutes??''} onChange={e=>patch({estimate_minutes:e.target.value||0})}/></Field>
          <Field label="Description"><textarea rows={2} value={chosen.description??''} onChange={e=>patch({description:e.target.value})}/></Field>
          {chosen.type!=='project'&&<Button onClick={remove}><Trash2 size={15}/> Remove branch</Button>}
        </div>}
      </div>
      <div className="rm-dialog-actions"><Button onClick={()=>{
        const id='n'+crypto.randomUUID();setDoc({...doc,nodes:[...nodes,{id,title:'New phase',type:'phase',parent:root?.id??null}]});setSelected(id);
      }}><Plus size={15}/> Phase</Button><Button onClick={()=>{
        const id='n'+crypto.randomUUID();setDoc({...doc,nodes:[...nodes,{id,title:'New task',type:'task',parent:chosen?.id??root?.id??null}]});setSelected(id);
      }}><Plus size={15}/> Task</Button></div>
      <details open={!!doc.dependencies?.length}><summary>Dependencies</summary>{(doc.dependencies??[]).map((edge,index)=><div className="rm-dependency-preview" key={index}>
        {(['source','target'] as const).map(key=><Field key={key} label={key==='source'?'Prerequisite':'Dependent task'}><select value={edge[key]}
          onChange={e=>setDoc({...doc,dependencies:doc.dependencies.map((d,i)=>i===index?{...d,[key]:e.target.value}:d)})}>
          {!nodes.some(n=>n.id===edge[key])&&<option value={edge[key]}>{edge[key]||'Choose task'}</option>}
          {nodes.filter(n=>n.type==='task').map(n=><option key={n.id} value={n.id}>{n.title}</option>)}</select></Field>)}
        <Field label="Type"><select value={edge.kind} onChange={e=>setDoc({...doc,dependencies:doc.dependencies.map((d,i)=>i===index?{...d,kind:e.target.value as typeof edge.kind}:d)})}>
          {Object.entries(dependencyTypes).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></Field>
        <Button aria-label="Remove dependency" onClick={()=>setDoc({...doc,dependencies:doc.dependencies.filter((_,i)=>i!==index)})}><Trash2 size={15}/></Button>
      </div>)}<Button onClick={()=>setDoc({...doc,dependencies:[...doc.dependencies,{source:'',target:'',kind:'FS',enforce:false}]})}><Plus size={15}/> Dependency</Button></details>
      <div className="rm-form-pair"><Field label="Import destination"><select value={target} onChange={e=>setTarget(e.target.value)}>
        <option value="standalone">Standalone roadmap</option><option value="project">New project</option>
        {!!projects.length&&<option value="merge">Merge into a project</option>}</select></Field>
        {target==='merge'&&<Field label="Project"><select value={existing} onChange={e=>setExisting(e.target.value)}><option value="">Choose a project</option>
          {projects.map(p=><option key={p.id} value={p.id}>{p.title}</option>)}</select></Field>}</div>
      {target!=='merge'&&<label className="check-label"><input type="checkbox" checked={repeat} onChange={e=>setRepeat(e.target.checked)}/> Allow an intentional copy of an earlier import</label>}
      </>}
      {error&&<p className="rm-error" role="alert">{error}</p>}
      {!!warnings.length&&<details open><summary>{warnings.length} import warnings</summary><ul>{warnings.map((warning,i)=><li key={i}>{warning}</li>)}</ul></details>}
    </div>
    <footer><Button onClick={close}>Cancel</Button><Button className="primary" disabled={!doc||!counts||busy||target==='merge'&&!existing}
      onClick={()=>void perform(()=>commit(doc!,target,existing?+existing:null,repeat))}>{busy?'Working…':'Confirm import'}</Button></footer>
  </Modal>;
}
