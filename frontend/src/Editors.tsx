import { useEffect, useState, type FormEvent } from 'react';
import { Plus, Save } from 'lucide-react';
import { call, priorities, statuses, taskStatuses, type Item, type Journal, type Preview, type Project, type Task, type TimeEntry, type Workspace } from './data';
import { Button, Field, Modal } from './ui';

export type Values = Record<string, FormDataEntryValue>;
export type Mutate = <T=void>(operation:string,payload?:object,message?:string)=>Promise<T>;
export type Notify = (message:string) => void;

export function read(event:FormEvent<HTMLFormElement>):Values {
  event.preventDefault();
  return Object.fromEntries(new FormData(event.currentTarget));
}
export const idOf=(value:FormDataEntryValue|undefined)=>value?Number(value):null;
export function Choices({name,items,value,empty='None'}:{name:string;items:Item[];value?:number|null;empty?:string}) {
  return <select name={name} defaultValue={value??''}><option value="">{empty}</option>
    {items.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}</select>;
}
export function TaskEditor({task,day,project,data,mutate,onClose}:{
  task?:Task;day?:string;project?:number;data:Workspace;mutate:Mutate;onClose:()=>void;
}) {
  const existing=!!task;
  const occurrence=task?.occurrence||'';
  const [advanced,setAdvanced]=useState(existing);
  const [roadmap,setRoadmap]=useState<number|null>(task?.roadmap_id??null);
  const [linked,setLinked]=useState<number|null>(task?.project_id??project??null);
  const [phase,setPhase]=useState<number|null>(task?.phase_id??null);
  const [reminder,setReminder]=useState('');
  const [busy,setBusy]=useState(false);
  useEffect(()=>{
    if(task&&!occurrence)call<string>('task',{action:'reminders',identifier:task.id}).then(setReminder).catch(()=>{});
  },[task?.id,occurrence]);
  const phases=data.phases.filter(item=>roadmap?item.roadmap_id===roadmap:item.project_id===linked&&!!linked);
  const parents=data.tasks.filter(item=>item.id!==task?.id&&!item.recurring&&item.phase_id===phase
    &&(phase!==null||(item.project_id===linked&&item.roadmap_id===roadmap)));
  return <Modal title={existing?'Edit task':'Quick add task'} onClose={()=>{if(!busy)onClose();}}>
    <form onSubmit={async event=>{
      const values=read(event);
      const rule=String(values.recurrence_rule||'').trim();
      const metadata=advanced&&!occurrence?{
        project_id:linked, category_id:idOf(values.category_id), roadmap_id:roadmap, phase_id:phase,
        parent_id:idOf(values.parent_id), estimate_minutes:Number(values.estimate_minutes||0),
        actual_minutes:Number(values.actual_minutes||0),recurring:rule?1:0,recurrence_rule:rule,
      }:!existing?{project_id:linked}:{};
      setBusy(true);
      try {
        await mutate('save_task',{identifier:task?.id,occurrence,values:{...values,...metadata}},existing?'Task saved':'Task added');
        onClose();
      } finally {setBusy(false);}
    }}><div className="form-body">
      <Field label="Task name"><input name="title" autoFocus required defaultValue={task?.title} placeholder="What needs to get done?"/></Field>
      <div className="form-grid"><Field label="Deadline"><input type="date" name="due_date" defaultValue={task?.due_date??day??''}/></Field>
        <Field label="Scheduled work date"><input type="date" name="scheduled_date" defaultValue={task?.scheduled_date??day??''}/></Field>
      </div>
      {occurrence&&<Field label="Deadline time"><input type="time" name="due_time" defaultValue={task?.due_time}/></Field>}
      {!existing&&<Button onClick={()=>setAdvanced(!advanced)} aria-expanded={advanced}>{advanced?'Fewer options':'More options'}</Button>}
      {advanced&&!occurrence&&<>
        <Field label="Description"><textarea name="description" defaultValue={task?.description}/></Field>
        <div className="form-grid">
          <Field label="Project"><select value={linked??''} onChange={e=>{setLinked(idOf(e.target.value));setPhase(null);}}>
            <option value="">Independent task</option>{data.projects.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}</select></Field>
          <Field label="Category"><Choices name="category_id" items={data.categories} value={task?.category_id}/></Field>
          <Field label="Roadmap"><select value={roadmap??''} onChange={e=>{setRoadmap(idOf(e.target.value));setPhase(null);}}>
            <option value="">None</option>{data.roadmaps.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}</select></Field>
          <Field label="Phase"><select value={phase??''} onChange={e=>setPhase(idOf(e.target.value))}>
            <option value="">None</option>{phases.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}</select></Field>
          <Field label="Parent task"><Choices key={String(phase)+String(linked)+String(roadmap)} name="parent_id" items={parents} value={task?.parent_id}/></Field>
          <Field label="Start date"><input type="date" name="start_date" defaultValue={task?.start_date}/></Field>
          <Field label="Deadline time"><input type="time" name="due_time" defaultValue={task?.due_time}/></Field>
          <Field label="Priority"><select name="priority" defaultValue={task?.priority??data.settings.default_priority}>{priorities.map(x=><option key={x}>{x}</option>)}</select></Field>
          <Field label="Status"><select name="status" defaultValue={task?.roadmap_blocked?'Blocked':task?.status}>{taskStatuses.map(x=><option key={x}>{x}</option>)}</select></Field>
          <Field label="Estimated minutes"><input type="number" min="0" name="estimate_minutes" defaultValue={task?.estimate_minutes||0}/></Field>
          <Field label="Actual minutes"><input type="number" min="0" name="actual_minutes" defaultValue={task?.actual_minutes||0}/></Field>
          <Field label="Repeat rule"><input list="repeat-rules" name="recurrence_rule" defaultValue={task?.recurrence_rule} placeholder="Optional"/>
            <datalist id="repeat-rules">{['Daily','Weekdays','Weekly','Monthly','Days:0,2,4','Every:2'].map(rule=><option key={rule} value={rule}/>)}</datalist></Field>
          <Field label="Repeat until"><input type="date" name="repeat_until" defaultValue={task?.repeat_until}/></Field>
          <Field label="Tags"><input name="tags" defaultValue={task?.tags}/></Field>
        </div>
        <Field label="Notes"><textarea name="notes" defaultValue={task?.notes}/></Field>
        <Field label="Resource links"><textarea name="resources" defaultValue={task?.resources}/></Field>
        <Field label="Reminders"><textarea name="reminder_text" value={reminder} onChange={e=>setReminder(e.target.value)} placeholder="Example: 1 @ 09:00"/></Field>
      </>}
    </div><footer><Button onClick={onClose}>Cancel</Button><Button type="submit" className="primary" disabled={busy}>{existing?<Save size={17}/>:<Plus size={17}/>} {existing?'Save changes':'Add task'}</Button></footer></form>
  </Modal>;
}
export function ProjectEditor({project,data,mutate,onClose}:{project?:Project;data:Workspace;mutate:Mutate;onClose:()=>void}) {
  const checklist=JSON.parse(project?.checklist||'[]') as {text:string;done:boolean}[];
  return <Modal title={project?'Edit project':'New project'} onClose={onClose}>
    <form onSubmit={async event=>{
      const values=read(event);
      const byText=new Map(checklist.map(item=>[item.text,item.done]));
      const items=String(values.checklist).split('\n').map(line=>line.trim()).filter(Boolean).map(line=>{
        const marked=line.match(/^\[([ xX])\]\s*(.*)$/);
        return {text:marked?.[2]??line,done:marked?marked[1].toLowerCase()==='x':byText.get(line)||false};
      });
      await mutate('save_project',{identifier:project?.id,values:{...values,category_id:idOf(values.category_id),progress:Number(values.progress),estimate_minutes:Number(values.estimate_minutes),checklist:JSON.stringify(items)}},'Project saved');
      onClose();
    }}><div className="form-body">
      <Field label="Project name"><input name="title" required autoFocus defaultValue={project?.title}/></Field>
      <Field label="Description"><textarea name="description" defaultValue={project?.description}/></Field>
      <div className="form-grid">
        <Field label="Status"><select name="status" defaultValue={project?.status||'In Progress'}>{statuses.map(status=><option key={status}>{status}</option>)}</select></Field>
        <Field label="Progress (%)"><input type="number" min="0" max="100" name="progress" defaultValue={project?.progress||0}/></Field>
        <Field label="Start date"><input type="date" name="start_date" defaultValue={project?.start_date}/></Field>
        <Field label="Deadline"><input type="date" name="due_date" defaultValue={project?.due_date}/></Field>
        <Field label="Category"><Choices name="category_id" items={data.categories} value={project?.category_id}/></Field>
        <Field label="Project color"><input type="color" name="color" defaultValue={project?.color||'#FF7139'}/></Field>
        <Field label="Priority"><select name="priority" defaultValue={project?.priority||'Medium'}>{priorities.map(priority=><option key={priority}>{priority}</option>)}</select></Field>
        <Field label="Estimated minutes"><input type="number" min="0" name="estimate_minutes" defaultValue={project?.estimate_minutes||0}/></Field>
        <Field label="Icon"><input name="icon" defaultValue={project?.icon}/></Field>
        <Field label="Tags"><input name="tags" defaultValue={project?.tags}/></Field>
        <Field label="GitHub"><input name="github" defaultValue={project?.github}/></Field>
        <Field label="Technologies"><input name="technologies" defaultValue={project?.technologies}/></Field>
      </div>
      <Field label="Checklist (one per line)"><textarea name="checklist" defaultValue={checklist.map(item=>`[${item.done?'x':' '}] ${item.text}`).join('\n')}/></Field>
      <Field label="Resource links"><textarea name="resources" defaultValue={project?.resources}/></Field>
      <Field label="Local references"><textarea name="files" defaultValue={project?.files}/></Field>
      <Field label="Notes"><textarea name="notes" defaultValue={project?.notes}/></Field>
    </div><footer><Button onClick={onClose}>Cancel</Button><Button type="submit" className="primary">Save project</Button></footer></form>
  </Modal>;
}
const journalFields=[['understood','What I understood'],['exercises','Practical work'],['problems','Problems encountered'],['solutions','Solutions'],['commands','Commands'],['resources','Resources'],['tomorrow','Tomorrow’s plan'],['notes','Notes']] as const;
export function JournalEditor({entry,data,mutate,onClose}:{entry?:Journal;data:Workspace;mutate:Mutate;onClose:()=>void}) {
  return <Modal title={entry?'Edit journal entry':'New journal entry'} onClose={onClose}>
    <form onSubmit={async event=>{const values=read(event);await mutate('save_journal',{identifier:entry?.id,values:{...values,minutes:Number(values.minutes),project_id:idOf(values.project_id),task_id:idOf(values.task_id)}},'Entry saved');onClose();}}>
      <div className="form-body"><Field label="Topic"><input name="title" required autoFocus defaultValue={entry?.title}/></Field>
        <div className="form-grid"><Field label="Date"><input name="day" type="date" required defaultValue={entry?.day||data.today}/></Field>
          <Field label="Time spent (minutes)"><input name="minutes" type="number" min="0" defaultValue={entry?.minutes||0}/></Field>
          <Field label="Project"><Choices name="project_id" items={data.projects} value={entry?.project_id}/></Field>
          <Field label="Task"><Choices name="task_id" items={data.tasks} value={entry?.task_id}/></Field></div>
        {journalFields.map(([key,title])=><Field key={key} label={title}><textarea name={key} defaultValue={entry?.[key]}/></Field>)}
      </div><footer><Button onClick={onClose}>Cancel</Button><Button className="primary" type="submit">Save entry</Button></footer>
    </form>
  </Modal>;
}
export function TimeEditor({entry,data,mutate,onClose}:{entry?:TimeEntry;data:Workspace;mutate:Mutate;onClose:()=>void}) {
  const localTime=entry?.started_at?new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:data.settings.timezone}).format(new Date(entry.started_at)):'';
  return <Modal title={entry?'Edit time entry':'Log time'} onClose={onClose}>
    <form onSubmit={async event=>{const values=read(event);await mutate('time_entry',{action:'save',identifier:entry?.id,values:{...values,minutes:Number(values.minutes),task_id:idOf(values.task_id),project_id:idOf(values.project_id)}},'Time saved');onClose();}}>
      <div className="form-body"><div className="form-grid">
        <Field label="Date"><input name="day" type="date" required defaultValue={entry?.day||data.today}/></Field>
        <Field label="Start time"><input name="clock" type="time" required defaultValue={localTime}/></Field>
        <Field label="Minutes"><input name="minutes" type="number" min="1" max="1440" required defaultValue={entry?Math.max(1,Math.round(entry.seconds/60)):30}/></Field>
        <Field label="Type"><select name="kind" defaultValue={entry?.kind}><option>Work</option><option>Break</option></select></Field>
        <Field label="Project"><Choices name="project_id" items={data.projects} value={entry?.project_id}/></Field>
        <Field label="Task"><Choices name="task_id" items={data.tasks} value={entry?.task_id}/></Field>
      </div><Field label="Category"><input name="category" defaultValue={entry?.category}/></Field>
      <Field label="Notes"><textarea name="note" defaultValue={entry?.note}/></Field></div>
      <footer><Button onClick={onClose}>Cancel</Button><Button className="primary" type="submit">Save time</Button></footer>
    </form>
  </Modal>;
}
export function ImportEditor({data,mutate,notify,onClose}:{data:Workspace;mutate:Mutate;notify:Notify;onClose:()=>void}) {
  const [outline,setOutline]=useState('');
  const [preview,setPreview]=useState<Preview|null>(null);
  return <Modal title="Import project" onClose={onClose}><div className="form-body">
    <Button onClick={async()=>{try {const result=await call<Preview|null>('file',{action:'project_import'});if(result)setPreview(result);} catch(e){notify(String(e));}}}>Choose Excel, CSV, Markdown or JSON</Button>
    {!preview&&<><Field label="Or paste a project outline"><textarea value={outline} onChange={e=>setOutline(e.target.value)} rows={6}/></Field>
      <Button disabled={!outline.trim()} onClick={async()=>{try{setPreview(await call<Preview>('parse_project',{outline}));}catch(e){notify(String(e));}}}>Validate outline</Button></>}
    {preview&&<form onSubmit={async event=>{const values=read(event);await mutate('import_project',{document:preview.document,existing:idOf(values.project),skip_duplicates:!!values.skip},'Project imported');onClose();}}>
      <div className="import-preview"><strong>{String((preview.document as {project?:{title?:string}}).project?.title||'Project')}</strong>
        <p>{preview.counts.phases||0} phases · {preview.counts.main||0} main tasks · {preview.counts.subtasks||0} subtasks</p>
        {preview.warnings.map((warning,index)=><p key={index}>{warning}</p>)}
        <details><summary>Review hierarchy</summary><pre>{JSON.stringify(preview.document,null,2)}</pre></details>
      </div><Field label="Merge into project"><Choices name="project" items={data.projects} empty="Create a new project"/></Field>
      <label className="check-label"><input type="checkbox" name="skip" defaultChecked/> Skip duplicates</label>
      <Button className="primary" type="submit">Import validated project</Button>
    </form>}
  </div></Modal>;
}
