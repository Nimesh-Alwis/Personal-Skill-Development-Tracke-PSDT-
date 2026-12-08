import { useState, type ReactNode } from 'react';
import { Check, ChevronRight, Clock3, Focus, Plus, SlidersHorizontal, Trash2 } from 'lucide-react';
import { minutes, priorities, taskStatuses, type Timer, type Workspace } from '../data';
import { read, type Mutate } from '../Editors';
import { Button, Field, Modal, Progress } from '../ui';
import { dependencyTypes, percent, typeLabel, type Dependency, type Node, type Style } from './model';
import { message } from './RoadmapImport';

export function NodeEditor({node,save,close}:{node:Node;save:(values:Record<string,unknown>)=>Promise<void>;close?:()=>void}){
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const row=node.record,task=node.type==='task';
  return <form className="rm-property-form" onSubmit={async e=>{
    const values:Record<string,unknown>=read(e);
    setBusy(true);setError('');
    try{
      if('estimate_minutes' in values)values.estimate_minutes=Number(values.estimate_minutes);
      if(task&&!values.due_date)values.due_time='';
      await save(values);
      close?.();
    }catch(reason){setError(message(reason));}finally{setBusy(false);}
  }}>
    <Field label="Title"><input name="title" autoFocus={!!close} required defaultValue={row.title}/></Field>
    <Field label="Description"><textarea name="description" rows={2} defaultValue={row.description}/></Field>
    {task&&<div className="rm-form-pair"><Field label="Status"><select name="status" defaultValue={row.roadmap_blocked?'Blocked':row.status} disabled={node.total>1||!!row.recurring}>
      {taskStatuses.map(status=><option key={status}>{status}</option>)}</select></Field>
      <Field label="Priority"><select name="priority" defaultValue={row.priority}>{priorities.map(p=><option key={p}>{p}</option>)}</select></Field></div>}
    <div className="rm-form-pair"><Field label="Start date"><input type="date" name="start_date" defaultValue={row.start_date}/></Field>
      <Field label="Deadline"><input type="date" name="due_date" defaultValue={row.due_date}/></Field></div>
    {task&&<div className="rm-form-pair"><Field label="Scheduled work"><input type="date" name="scheduled_date" defaultValue={row.scheduled_date}/></Field>
      <Field label="Deadline time"><input type="time" name="due_time" defaultValue={row.due_time}/></Field></div>}
    {row.estimate_minutes!==undefined&&<Field label="Estimated minutes"><input name="estimate_minutes" type="number" min="0" defaultValue={row.estimate_minutes}/></Field>}
    {row.notes!==undefined&&<Field label="Notes"><textarea name="notes" rows={2} defaultValue={row.notes}/></Field>}
    {row.tags!==undefined&&<Field label="Tags"><input name="tags" defaultValue={row.tags}/></Field>}
    {error&&<p className="rm-error" role="alert">{error}</p>}
    <Button type="submit" className="primary" disabled={busy}>{busy?'Saving…':'Save details'}</Button>
  </form>;
}
export function NodeProperties({node,parent,style,box,save,styleChange,children,dependencyRows,reset}:{node:Node;parent?:Node;
  style?:Style;box?:{width:number;height:number};save:(values:Record<string,unknown>)=>Promise<void>;
  styleChange:(style:Partial<Style>)=>void;children:ReactNode;dependencyRows:ReactNode;reset:()=>void}){
  return <div className="rm-properties-body">
    <div className="rm-properties-heading"><small>{typeLabel(node)}</small><h2>{node.record.title}</h2>
      {parent&&<p>{parent.record.title} <ChevronRight size={12}/> {typeLabel(node)}</p>}</div>
    <div className="rm-property-summary">
      <div><strong>{percent(node)}%</strong><small>{node.completed} of {node.total} tasks</small></div>
      <div><strong>{minutes(node.seconds/60)}</strong><small>Tracked work</small></div>
    </div>
    <Progress value={percent(node)} label="Branch progress"/>
    {node.blocked&&<p className="rm-blocked">{node.record.roadmap_blocked?'Blocked':'Blocked by a dependency'}</p>}
    <div className="rm-property-actions">{children}</div>
    <details open><summary>Details</summary><NodeEditor key={JSON.stringify(node.record)} node={node} save={save}/></details>
    {node.type==='task'&&<details><summary>Dependencies</summary>{dependencyRows}</details>}
    <details><summary>Appearance</summary><div className="rm-appearance">
      <div className="rm-form-pair"><Field label="Color"><input type="color" value={style?.color??'#8b5cf6'} onChange={e=>styleChange({color:e.target.value})}/></Field>
        <Field label="Icon"><input key={style?.icon} maxLength={16} placeholder="Optional" defaultValue={style?.icon}
          onBlur={e=>styleChange({icon:e.target.value})}/></Field></div>
      <Field label="Shape"><select value={style?.shape??'rounded'} onChange={e=>styleChange({shape:e.target.value as Style['shape']})}>
        {Object.entries({rounded:'Rounded rectangle',rectangle:'Rectangle',circle:'Circle',diamond:'Diamond',pill:'Pill',note:'Note card'})
          .map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></Field>
      <div className="rm-form-pair">{(['width','height'] as const).map((key,i)=><Field key={key} label={i?'Height':'Width'}>
        <input key={style?.[key]??box?.[key]} type="number" min={i?72:140} max={i?480:720} defaultValue={style?.[key]??box?.[key]??(i?128:235)}
          disabled={style?.locked} onBlur={e=>{
            if(e.target.value)styleChange({[key]:Math.max(i?72:140,Math.min(i?480:720,+e.target.value))});
          }}/></Field>)}</div>
      <label className="check-label"><input type="checkbox" checked={style?.locked??false} onChange={e=>styleChange({locked:e.target.checked})}/> Lock position</label>
      <Button onClick={reset}><SlidersHorizontal size={14}/> Reset appearance</Button>
    </div></details>
  </div>;
}
export function DependencyRows({edges,nodes,node,add,edit,remove}:{edges:Dependency[];nodes:Node[];node:Node;
  add:()=>void;edit:(edge:Dependency)=>void;remove:(edge:Dependency)=>void}){
  return <div className="rm-dependency-list">{edges.filter(e=>e.source===node.id||e.target===node.id).map(e=>{
    const incoming=e.target===node.id;
    const title=nodes.find(n=>n.id===(incoming?e.source:e.target))?.record.title;
    return <div key={e.source+e.target}><Button onClick={()=>edit(e)} title={dependencyTypes[e.kind]}>
      {incoming?'←':'→'} {title}<small>{e.kind} · {e.enforce?'Enforced':'Warning'}</small></Button>
      <Button className="icon" aria-label={'Remove dependency with '+title} onClick={()=>remove(e)}><Trash2 size={14}/></Button></div>;
  })}<Button onClick={add}><Plus size={14}/> Add dependency</Button></div>;
}
export function DependencyDialog({edge,nodes,close,save,related,editing=false}:{edge:Partial<Dependency>;nodes:Node[];close:()=>void;
  save:(edge:Dependency)=>Promise<void>;related:(source:string,target:string)=>void;editing?:boolean}){
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [kind,setKind]=useState<string>(edge.kind??'FS');
  return <Modal title="Task dependency" onClose={close}><form onSubmit={async e=>{
    const data=read(e);setBusy(true);
    try{
      const from=editing?edge.source!:String(data.source),to=editing?edge.target!:String(data.target);
      if(kind==='relation')related(from,to);
      else await save({source:from,target:to,kind:kind as Dependency['kind'],enforce:!!data.enforce});
      close();
    }
    catch(reason){setError(message(reason));}finally{setBusy(false);}
  }}><div className="form-body">
    {(['source','target'] as const).map(key=><Field key={key} label={key==='source'?'Prerequisite task':'Dependent task'}>
      <select name={key} defaultValue={edge[key]??''} required disabled={editing}><option value="">Choose a task</option>
        {nodes.filter(n=>n.type==='task').map(n=><option key={n.id} value={n.id}>{n.record.title}</option>)}</select></Field>)}
    <Field label="Connection type"><select name="kind" value={kind} onChange={e=>setKind(e.target.value)}>
      {Object.entries(dependencyTypes).map(([key,label])=><option key={key} value={key}>{label}</option>)}
      {!editing&&<option value="relation">Informational relationship</option>}</select></Field>
    {kind!=='relation'&&<label className="check-label"><input name="enforce" type="checkbox" defaultChecked={edge.enforce}/> Enforce prerequisite across Toodle</label>}
    {error&&<p className="rm-error" role="alert">{error}</p>}
  </div><footer><Button onClick={close}>Cancel</Button><Button className="primary" type="submit" disabled={busy}>Save dependency</Button></footer></form></Modal>;
}
export function RoadmapTime({node,timer,data,mutate,close}:{node:Node;timer:Timer;data:Workspace;mutate:Mutate;close:()=>void}){
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [length,setLength]=useState(25);
  const task_id=node.type==='task'?node.record.id:undefined;
  const project_id=node.type==='project'?node.record.effective_project_id:node.record.effective_project_id??node.record.project_id;
  const time=async(action:string,minutes=0)=>{
    setBusy(true);setError('');
    try{await mutate('timer',{action,minutes,task_id,project_id});}catch(reason){setError(message(reason));}
    finally{setBusy(false);}
  };
  return <Modal title={'Time tracking · '+node.record.title} onClose={close}><div className="form-body">
    <div className="rm-property-summary">
      <div><strong>{minutes(node.seconds/60)}</strong><small>Tracked</small></div>
      <div><strong>{minutes(node.record.estimate_minutes||0)}</strong><small>Estimated</small></div>
      <div><strong>{minutes(timer.elapsed/60)}</strong><small>{timer.state==='idle'?'Idle':timer.task||timer.kind}</small></div>
    </div>
    {timer.state==='idle'?<div className="rm-dialog-actions">
      <Button disabled={busy} onClick={()=>void time('start')}><Clock3 size={16}/> Start timer</Button>
      <Button disabled={busy} onClick={()=>void time('start',length)}><Focus size={16}/> Pomodoro</Button>
      <Button disabled={busy} onClick={()=>void time('break',5)}>5-minute break</Button>
      <input aria-label="Pomodoro minutes" type="number" min="1" max="240" value={length} onChange={e=>setLength(Math.min(240,Math.max(1,+e.target.value)))}/>
    </div>:<div className="rm-dialog-actions">
      <Button disabled={busy} onClick={()=>void time(timer.state==='running'?'pause':'resume')}>{timer.state==='running'?'Pause':'Resume'} active timer</Button>
      <Button disabled={busy} onClick={()=>void time('stop')}>Stop and save time</Button>
    </div>}
    <details><summary>Manual time entry</summary><form className="rm-property-form" onSubmit={async e=>{
      const values=read(e);setBusy(true);setError('');
      try{await mutate('time_entry',{action:'save',values:{...values,minutes:Number(values.minutes),task_id,project_id}},'Time saved');close();}
      catch(reason){setError(message(reason));}finally{setBusy(false);}
    }}>
      <div className="rm-form-pair"><Field label="Date"><input type="date" name="day" required defaultValue={data.today}/></Field>
        <Field label="Start time"><input type="time" name="clock" required/></Field></div>
      <div className="rm-form-pair"><Field label="Minutes"><input type="number" name="minutes" required min="1" max="1440" defaultValue="25"/></Field>
        <Field label="Type"><select name="kind"><option>Work</option><option>Break</option></select></Field></div>
      <Field label="Note"><input name="note"/></Field><Button type="submit" disabled={busy}><Check size={15}/> Save time</Button>
    </form></details>
    {error&&<p className="rm-error" role="alert">{error}</p>}
  </div><footer><Button onClick={close}>Close</Button></footer></Modal>;
}
