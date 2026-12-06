import { useEffect, useMemo, useState } from 'react';
import { Archive, CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, Clock3, Copy, Download, FolderKanban, GripVertical, LayoutGrid, List, Pencil, Plus, RotateCcw, Search, Square, Trash2, Upload, Volume2, VolumeX } from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import { addDays, call, dayLabel, minutes, monthCells, taskKey, toDate, type Block, type CalendarData, type Journal, type Project, type Task, type TimeEntry, type Timer, type Workspace } from './data';
import { Choices, idOf, read, type Mutate, type Notify } from './Editors';
import { TimerControls, WeekChart, type Go } from './Dashboard';
import { Button, Deadline, Empty, Field, Heading, Modal, Progress, TaskLine } from './ui';

type OpenTask=(task?:Task,day?:string,project?:number)=>void;
type Toggle=(task:Task)=>void;
type RowActions={onTask:OpenTask;toggle:Toggle;mutate:Mutate;notify:Notify};

export function TasksPage({data,page,scope,project,actions}:{data:Workspace;page:string;scope:string;project?:number;actions:RowActions}) {
  const [rows,setRows]=useState<Task[]>([]);
  const [loaded,setLoaded]=useState(false);
  const [query,setQuery]=useState('');
  const [selected,setSelected]=useState('');
  const [layout,setLayout]=useState('list');
  const [status,setStatus]=useState('');
  const [priority,setPriority]=useState('');
  const [day,setDay]=useState(data.today);
  const [confirm,setConfirm]=useState<Task|null>(null);
  useEffect(()=>{
    let live=true;
    call<Task[]>('tasks',{scope,project,day}).then(result=>{if(live){setRows(result);setLoaded(true);}}).catch(error=>{if(live)actions.notify(String(error));});
    return()=>{live=false;};
  },[scope,project,day,data]);
  const shown=rows.filter(task=>(!status||task.status===status)&&(!priority||task.priority===priority)
    &&[task.title,task.project,task.category,task.notes,task.tags].some(text=>text?.toLowerCase().includes(query.toLowerCase())));
  const picked=shown.find(task=>taskKey(task)===selected);
  const title=scope==='project'?(data.projects.find(item=>item.id===project)?.title||'Project tasks'):
    page==='All Tasks'?({'completed':'Completed','active_completed':'Completed tasks','pending':'Pending tasks','progress':'In progress','total':'All counted tasks','Critical':'Critical deadlines','Due today':'Due today'}[scope]||page):page;
  function operate(action:string,row:Task,offset?:number) {
    return actions.mutate('task',{action,identifier:row.id,occurrence:row.occurrence,offset,day:scope==='Today'?day:undefined});
  }
  const groups=layout==='board'?['Not Started','In Progress','On Hold','Completed'].map(name=>[name,shown.filter(task=>task.status===name)] as const):
    page==='Today'?[['To do',shown.filter(task=>task.status!=='Completed')],['Done',shown.filter(task=>task.status==='Completed')]] as const:
      layout==='grouped'?[...new Set(shown.map(r=>r.project||r.phase||'Independent tasks'))].map(name=>[name,shown.filter(r=>(r.project||r.phase||'Independent tasks')===name)] as const):[['',shown]] as const;
  return <>
    <Heading title={title} action={<Button className="primary" onClick={()=>actions.onTask(undefined,page==='Today'?day:undefined,project)}><Plus size={17}/> Add task</Button>}/>
    <div className="filters">
      <label className="inline-search"><Search size={16}/><input aria-label="Filter tasks" placeholder="Filter tasks…" value={query} onChange={e=>setQuery(e.target.value)}/></label>
      {page==='Today'&&<input aria-label="Planning date" type="date" value={day} onChange={e=>setDay(e.target.value||data.today)}/>}
      <select aria-label="Task status" value={status} onChange={e=>setStatus(e.target.value)}><option value="">All statuses</option>{['Not Started','In Progress','On Hold','Completed'].map(value=><option key={value}>{value}</option>)}</select>
      <select aria-label="Task priority" value={priority} onChange={e=>setPriority(e.target.value)}><option value="">All priorities</option>{['Critical','High','Medium','Low'].map(value=><option key={value}>{value}</option>)}</select>
      {page==='All Tasks'&&<select aria-label="Task layout" value={layout} onChange={e=>setLayout(e.target.value)}><option value="list">List</option><option value="grouped">By project</option><option value="board">Kanban</option></select>}
    </div>
    <div className={`task-workspace ${picked?'has-sidebar':''}`}>
      <section className={`surface work-list ${layout==='board'?'kanban':''}`} aria-label="Tasks">
        {!loaded?<Empty>Loading tasks…</Empty>:!shown.length?<Empty>No tasks match this view.</Empty>:groups.map(([name,group])=>
          (group.length||layout==='board')&&<div key={name} className={name==='Done'?'done-group':''}>
            {name&&<h2 className="list-section-title">{name}<span>{group.length}</span></h2>}
            {group.map(task=><div key={taskKey(task)} className={taskKey(task)===selected?'selected-task':''}>
              <TaskLine task={task} onToggle={()=>actions.toggle(task)} onOpen={()=>setSelected(taskKey(task))}/>
              {layout==='board'&&<select className="kanban-status" aria-label={`Status for ${task.title}`} value={task.status}
                onChange={e=>{const next=e.target.value;if(task.recurring||next==='Completed'||task.status==='Completed')void actions.mutate('task',{action:'complete',identifier:task.id,occurrence:task.occurrence,done:next==='Completed'});else void actions.mutate('save_task',{identifier:task.id,values:{status:next}});}}>
                {['Not Started','In Progress','On Hold','Completed'].map(value=><option key={value}>{value}</option>)}</select>}
            </div>)}
          </div>)}
      </section>
      <AnimatePresence>{picked&&<motion.aside className="surface detail-panel" initial={{opacity:0,x:10}} animate={{opacity:1,x:0}} exit={{opacity:0,x:10}}>
        <h2>{picked.title}</h2><Deadline task={picked}/>
        {picked.description&&<p className="muted whitespace-pre-wrap">{picked.description}</p>}
        <dl><dt>Deadline</dt><dd>{dayLabel(picked.due_date)} {picked.due_time}</dd>
          <dt>Scheduled</dt><dd>{picked.scheduled_date?dayLabel(picked.scheduled_date):'Unscheduled'}</dd>
          <dt>Priority</dt><dd>{picked.priority}</dd></dl>
        <div className="action-grid">
          <Button onClick={()=>actions.onTask(picked)}><Pencil size={15}/> Edit</Button>
          <Button onClick={()=>actions.toggle(picked)}><Check size={15}/> {picked.status==='Completed'?'Reopen':'Mark done'}</Button>
          <Button onClick={()=>void operate('duplicate',picked)}><Copy size={15}/> Duplicate</Button>
          <Button onClick={()=>void operate(picked.archived?'restore':'archive',picked)}><Archive size={15}/> {picked.archived?'Restore':'Archive'}</Button>
          {picked.occurrence&&<Button onClick={()=>actions.onTask({...picked,occurrence:''})}>Edit series</Button>}
          <Button onClick={()=>void actions.mutate('timer',{action:'start',task_id:picked.id,minutes:0},'Timer started')}><Clock3 size={15}/> Start timer</Button>
          <Button onClick={()=>void operate('move',picked,-1)}><GripVertical size={15}/> Move up</Button>
          <Button onClick={()=>void operate('move',picked,1)}><GripVertical size={15}/> Move down</Button>
          <Button className="danger-text" onClick={()=>setConfirm(picked)}><Trash2 size={15}/> Delete</Button>
        </div>
      </motion.aside>}</AnimatePresence>
    </div>
    {confirm&&<Confirm title={confirm.occurrence?'Skip occurrence?':'Delete task?'} onClose={()=>setConfirm(null)}
      action={async()=>{await operate('delete',confirm);setConfirm(null);setSelected('');}}>
      {confirm.occurrence?'This removes the selected occurrence from the calendar.':`Delete “${confirm.title}” and any subtasks?`}
    </Confirm>}
  </>;
}

export function Confirm({title,children,onClose,action}:{title:string;children:React.ReactNode;onClose:()=>void;action:()=>Promise<void>}) {
  const [busy,setBusy]=useState(false);
  return <Modal title={title} onClose={onClose}><div className="form-body">{children}</div><footer>
    <Button onClick={onClose}>Cancel</Button><Button className="primary" disabled={busy} onClick={async()=>{setBusy(true);try{await action();}finally{setBusy(false);}}}>Confirm</Button>
  </footer></Modal>;
}
export function ProjectsPage({data,scope,selected,go,actions,edit,onImport}:{data:Workspace;scope:string;selected?:number;go:Go;
  actions:RowActions;edit:(project?:Project)=>void;onImport:()=>void}) {
  const [tab,setTab]=useState(scope==='muted'?'Muted':scope==='active'?'Active':'All');
  const [expanded,setExpanded]=useState<number|null>(selected??null);
  const [query,setQuery]=useState('');
  const [remove,setRemove]=useState<Project|null>(null);
  const [archive,setArchive]=useState(true);
  const visible=data.projects.filter(project=>(tab==='All'||tab==='Muted'&&project.is_muted||tab==='Archived'&&project.archived
    ||tab==='Active'&&!project.archived&&!project.is_muted&&!['Completed','On Hold'].includes(project.status))
    &&project.title.toLowerCase().includes(query.toLowerCase()));
  const picked=visible.find(project=>project.id===expanded);
  function openProject(project:Project) {go('All Tasks',`project:${project.id}`);}
  return <>
    <Heading title="Projects" action={<div className="row-actions"><Button onClick={onImport}><Upload size={17}/> Import</Button><Button className="primary" onClick={()=>edit()}><Plus size={17}/> New project</Button></div>}/>
    <div className="filters"><div className="segments" aria-label="Project views">{['All','Active','Muted','Archived'].map(name=><Button className={tab===name?'is-active':''} key={name} aria-pressed={tab===name} onClick={()=>setTab(name)}>{name}</Button>)}</div>
      <label className="inline-search"><Search size={16}/><input aria-label="Search projects" placeholder="Search projects…" value={query} onChange={e=>setQuery(e.target.value)}/></label></div>
    {!visible.length?<Empty>No projects match this view.</Empty>:<div className={`task-workspace ${picked?'has-sidebar':''}`}><div className="project-grid">{visible.map(project=>
      <motion.article layout key={project.id} className={`surface project-card ${picked?.id===project.id?'project-selected':''}`}>
        <button type="button" className="project-card-top" aria-expanded={expanded===project.id} aria-controls={picked?.id===project.id?'project-actions':undefined} onClick={()=>setExpanded(expanded===project.id?null:project.id)}>
          <span className="project-symbol" style={{color:project.color||'var(--accent)'}}><FolderKanban size={20}/></span>
          <span><strong>{project.title}</strong><small>{project.archived?'Archived':project.is_muted?'Muted':project.status}</small></span>
          <ChevronDown size={17} className={expanded===project.id?'rotated':''}/>
        </button>
        <div className="project-progress"><span>Progress</span><b>{project.progress}%</b></div>
        <Progress value={project.progress} label={`Progress for ${project.title}`}/>
        <AnimatePresence>{expanded===project.id&&<motion.div className="project-expanded" initial={{opacity:0,y:-5}} animate={{opacity:1,y:0}} exit={{opacity:0,y:-5}}>
          <p>{project.description||project.notes}</p>
        </motion.div>}</AnimatePresence>
      </motion.article>)}</div>
      {picked&&<motion.aside id="project-actions" aria-label="Selected project actions" className="surface detail-panel"
        initial={{opacity:0,x:10}} animate={{opacity:1,x:0}} key={picked.id}>
        <h2>{picked.title}</h2><p className="muted">{dayLabel(picked.due_date)}</p>
        <div className="action-grid">
          <Button onClick={()=>openProject(picked)}><List size={15}/> Linked tasks</Button>
          <Button onClick={()=>actions.onTask(undefined,undefined,picked.id)}><Plus size={15}/> Add task</Button>
          <Button onClick={()=>edit(picked)}><Pencil size={15}/> Edit</Button>
          <Button onClick={()=>void actions.mutate('project',{action:'mute',identifier:picked.id})}>{picked.is_muted?<Volume2 size={15}/>:<VolumeX size={15}/>} {picked.is_muted?'Unmute':'Mute'}</Button>
          <Button onClick={()=>void actions.mutate('project',{action:'archive',identifier:picked.id})}><Archive size={15}/> {picked.archived?'Restore':'Archive'}</Button>
          <Button onClick={()=>void actions.mutate('project',{action:'duplicate',identifier:picked.id})}><Copy size={15}/> Duplicate</Button>
          <Button onClick={()=>void actions.mutate('file',{action:'project_export',identifier:picked.id})}><Download size={15}/> Export</Button>
          {!picked.is_muted&&!picked.archived&&<Button onClick={()=>void actions.mutate('timer',{action:'start',project_id:picked.id,minutes:0},'Project timer started')}><Clock3 size={15}/> Start timer</Button>}
          <Button className="danger-text" onClick={()=>{setArchive(true);setRemove(picked);}}><Trash2 size={15}/> Delete</Button>
        </div>
      </motion.aside>}
    </div>}
    {remove&&<Confirm title={`Delete ${remove.title}?`} onClose={()=>setRemove(null)}
      action={async()=>{await actions.mutate('project',{action:'delete',identifier:remove.id,archive_tasks:archive},'Project deleted');setRemove(null);}}>
      <label className="check-label"><input type="checkbox" checked={archive} onChange={e=>setArchive(e.target.checked)}/> Archive tasks owned only by this project</label>
    </Confirm>}
  </>;
}
export function CalendarPage({data,day,setDay,actions}:{data:Workspace;day:string;setDay:(day:string)=>void;actions:RowActions}) {
  const [mode,setMode]=useState('Month');
  const [result,setResult]=useState<CalendarData>({days:{},blocks:[]});
  const [block,setBlock]=useState<Block|false|null>(null);
  const [completed,setCompleted]=useState(true);
  const [drag,setDrag]=useState<Task|null>(null);
  const [pending,setPending]=useState<{task:Task; target:string}|null>(null);
  const [dateField,setDateField]=useState('scheduled_date');
  const dayOfWeek=(toDate(day).getDay()+6)%7;
  const firstWeek=addDays(day,-dayOfWeek);
  const cells=mode==='Week'?Array.from({length:7},(_,index)=>addDays(firstWeek,index)):monthCells(day);
  const first=cells[0],last=cells.at(-1)!;
  useEffect(()=>{let live=true;
    call<CalendarData>('calendar',{first,last}).then(value=>{if(live)setResult(value);}).catch(error=>{if(live)actions.notify(String(error));});
    return()=>{live=false;};
  },[first,last,data]);
  const list=(entries:Task[])=>entries.filter(task=>completed||task.status!=='Completed');
  const move=(amount:number)=>{
    if(mode==='Day'){setDay(addDays(day,amount));return;}
    if(mode==='Week'){setDay(addDays(day,amount*7));return;}
    const date=toDate(day.slice(0,7)+'-01');date.setMonth(date.getMonth()+amount);
    setDay(`${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-01`);
  };
  const agenda=mode==='Agenda'?[...new Set([...Object.keys(result.days),...result.blocks.map(block=>block.day)])]
    .sort().filter(key=>key.slice(0,7)===day.slice(0,7)):[day];
  return <>
    <Heading title="Calendar" action={<Button className="primary" onClick={()=>actions.onTask(undefined,day)}><Plus size={17}/> Add task</Button>}/>
    <div className="filters calendar-tools"><Button className="icon" aria-label="Previous period" onClick={()=>move(-1)}><ChevronLeft size={17}/></Button>
      <Button className="icon" aria-label="Next period" onClick={()=>move(1)}><ChevronRight size={17}/></Button>
      <strong>{dayLabel(day,{month:'long',year:'numeric'})}</strong><Button onClick={()=>setDay(data.today)}>Today</Button>
      <input type="date" value={day} aria-label="Calendar date" onChange={e=>{if(e.target.value)setDay(e.target.value);}}/>
      <select aria-label="Calendar mode" value={mode} onChange={e=>setMode(e.target.value)}>{['Month','Week','Agenda','Day'].map(name=><option key={name}>{name}</option>)}</select>
      <label className="check-label"><input type="checkbox" checked={completed} onChange={e=>setCompleted(e.target.checked)}/> Show done</label>
    </div>
    {(mode==='Month'||mode==='Week')&&<div className="surface calendar-grid">
      {['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(name=><span key={name} className="calendar-heading">{name}</span>)}
      {cells.map(item=><button type="button" key={item} onClick={()=>setDay(item)} aria-pressed={item===day}
        onDragOver={event=>{if(drag)event.preventDefault();}}
        onDrop={event=>{if(drag){event.preventDefault();setPending({task:drag,target:item});setDrag(null);}}}
        aria-label={dayLabel(item,{weekday:'long',month:'long',day:'numeric'})} className={item===day?'date-selected':item.slice(0,7)!==day.slice(0,7)?'date-outside':''}>
        <strong>{Number(item.slice(-2))}</strong><span>{list(result.days[item]||[]).length||''}</span>
      </button>)}
    </div>}
    <section className="surface work-list"><header className="list-head"><h2>{mode==='Agenda'?'Agenda':dayLabel(day,{weekday:'long',month:'long',day:'numeric'})}</h2>
      <Button onClick={()=>setBlock(false)}><Plus size={16}/> Time block</Button></header>
      {agenda.length===0&&<Empty>No deadlines or scheduled tasks in this period.</Empty>}
      {agenda.map(key=><div key={key}>{mode==='Agenda'&&<h3 className="list-section-title">{dayLabel(key,{weekday:'short',month:'short',day:'numeric'})}</h3>}
        {list(result.days[key]||[]).map(task=><div key={taskKey(task)} draggable={task.status!=='Completed'&&(mode==='Month'||mode==='Week')}
          onDragStart={event=>{event.dataTransfer.setData('text/plain',taskKey(task));event.dataTransfer.effectAllowed='move';setDrag(task);}}
          onDragEnd={()=>setDrag(null)}><TaskLine task={task} onOpen={()=>actions.onTask(task)} onToggle={()=>actions.toggle(task)}/></div>)}
        {result.blocks.filter(item=>item.day===key).map(item=><Button key={item.id} className="block-row" onClick={()=>setBlock(item)}><Clock3 size={16}/> {item.title} · {item.clock||'Any time'} · {item.minutes} min</Button>)}
        {mode!=='Agenda'&&!list(result.days[key]||[]).length&&!result.blocks.some(item=>item.day===key)&&<Empty>Nothing scheduled for this day.</Empty>}
      </div>)}
    </section>
    {pending&&<Confirm title="Change task date?" onClose={()=>setPending(null)} action={async()=>{
      await actions.mutate('save_task',{identifier:pending.task.id,occurrence:pending.task.occurrence,
        values:{[dateField]:pending.target}},'Task date updated');
      setDay(pending.target);setPending(null);
    }}>
      <p>{pending.task.title} · {dayLabel(pending.target)}</p>
      <Field label="Date to change"><select value={dateField} onChange={event=>setDateField(event.target.value)}>
        <option value="scheduled_date">Scheduled work</option><option value="due_date">Deadline</option>
      </select></Field>
    </Confirm>}
    {block!==null&&<Modal title={block?'Edit time block':'Add time block'} onClose={()=>setBlock(null)}>
      <form onSubmit={async event=>{const values=read(event);await actions.mutate('plan_block',{identifier:block?block.id:undefined,values:{...values,minutes:Number(values.minutes),task_id:idOf(values.task_id)}},'Time block saved');setBlock(null);}}>
        <div className="form-body"><Field label="Title"><input name="title" required defaultValue={block?block.title:''}/></Field>
          <div className="form-grid"><Field label="Date"><input type="date" name="day" required defaultValue={block?block.day:day}/></Field>
            <Field label="Time"><input type="time" name="clock" defaultValue={block?block.clock:''}/></Field>
            <Field label="Minutes"><input type="number" name="minutes" min="1" max="1440" defaultValue={block?block.minutes:30}/></Field>
            <Field label="Linked task"><Choices name="task_id" items={data.tasks} value={block?block.task_id:null}/></Field></div>
        </div><footer>{block&&<Button className="danger-text" onClick={async()=>{await actions.mutate('plan_block',{identifier:block.id,delete:true,values:{}},'Time block deleted');setBlock(null);}}>Delete</Button>}
        <Button className="primary" type="submit">Save time block</Button></footer>
      </form>
    </Modal>}
  </>;
}

export function FocusPage({data,timer,control}:{data:Workspace;timer:Timer;control:(action:string,length?:number,task?:number)=>void}) {
  const [linked,setLinked]=useState('');
  const [custom,setCustom]=useState(25);
  return <><Heading title="Focus Mode"/>
    <section className="surface focus-page"><h2>Focus session</h2>
      {timer.state==='idle'&&<Field label="Task"><select value={linked} onChange={e=>setLinked(e.target.value)}><option value="">General work</option>
        {data.tasks.filter(task=>task.status!=='Completed').map(task=><option key={task.id} value={task.id}>{task.title}</option>)}</select></Field>}
      <TimerControls timer={timer} showPreset control={(action,length)=>control(action,length,linked?Number(linked):undefined)}/>
      {timer.state==='idle'&&<div className="row-actions custom-focus"><label>Custom minutes <input aria-label="Custom focus minutes" type="number" min={1} max={240} value={custom} onChange={e=>setCustom(Number(e.target.value))}/></label>
        <Button disabled={custom<1||custom>240} onClick={()=>control('start',custom,linked?Number(linked):undefined)}>Start custom</Button><Button onClick={()=>control('break',0)}>Start break</Button></div>}
      {timer.recoverable!==null&&<div className="row-actions"><Button onClick={()=>control('recover')}>Resume interrupted session</Button><Button onClick={()=>control('dismiss')}>Dismiss recovery</Button></div>}
    </section></>;
}
export function TimePage({data,act,edit}:{data:Workspace;act:Mutate;edit:(entry?:TimeEntry)=>void}) {
  const [kind,setKind]=useState('All');
  const [remove,setRemove]=useState<TimeEntry|null>(null);
  return <><Heading title="Time Tracker" action={<Button className="primary" onClick={()=>edit()}><Plus size={17}/> Log time</Button>}/>
    <div className="summary-grid">{[['Productive today',minutes(data.worked/60)],['Tracked today',minutes(data.tracked/60)],['Breaks today',minutes(data.breaks/60)],['Target remaining',minutes(data.target-data.worked/60)]].map(([label,value])=>
      <section className="surface stat" key={label}><h2>{label}</h2><strong>{value}</strong></section>)}</div>
    <section className="surface work-list"><header className="list-head"><h2>Time entries</h2><select aria-label="Entry type" value={kind} onChange={e=>setKind(e.target.value)}><option>All</option><option>Work</option><option>Break</option></select></header>
      {data.entries.filter(entry=>kind==='All'||entry.kind===kind).map(entry=><div className="data-row" key={entry.id}>
        <div><strong>{entry.task||entry.project||entry.category}</strong><small>{dayLabel(entry.day)} · {entry.kind}</small></div>
        <b>{minutes(entry.seconds/60)}</b><Button aria-label="Edit time entry" className="icon" onClick={()=>edit(entry)}><Pencil size={16}/></Button>
        <Button aria-label="Delete time entry" className="icon" onClick={()=>setRemove(entry)}><Trash2 size={16}/></Button>
      </div>)}
      {!data.entries.length&&<Empty>No time entries in the past 90 days.</Empty>}
    </section>
    {remove&&<Confirm title="Delete time entry?" onClose={()=>setRemove(null)} action={async()=>{await act('time_entry',{action:'delete',identifier:remove.id},'Entry deleted');setRemove(null);}}>This removes the selected time entry.</Confirm>}
  </>;
}
export function AnalyticsPage({data}:{data:Workspace}) {
  const groups=Object.entries(data.analytics.breakdown);
  const total=data.totals.total||0;
  const done=data.totals.Completed||0;
  return <><Heading title="Analytics"/>
    <div className="summary-grid">{[['Completed',`${done} / ${total}`],['On time',data.analytics.onTime[1]?`${Math.round(100*data.analytics.onTime[0]/data.analytics.onTime[1])}%`:'No dated completions'],
      ['Recurring completions',data.analytics.repeats.join(' / ')],['Estimated workload',minutes(data.analytics.estimated)]].map(([title,value])=>
      <section key={title} className="surface stat"><h2>{title}</h2><strong>{value}</strong></section>)}</div>
    <div className="analysis-grid"><section className="surface work-list"><h2>Weekly productivity</h2><WeekChart days={data.weekly} today={data.today}/></section>
      <section className="surface work-list"><h2>Time by category</h2>{Object.entries(data.byCategory).sort((a,b)=>b[1]-a[1]).map(([name,seconds])=><div className="data-row" key={name}><strong>{name}</strong><b>{minutes(seconds/60)}</b></div>)}
        {!Object.keys(data.byCategory).length&&<Empty>No productive time recorded.</Empty>}</section>
      {groups.map(([group,entries])=><section className="surface work-list" key={group}><h2>Progress by {group}</h2>
        {Object.entries(entries).map(([name,counts])=><div key={name} className="analysis-progress"><div><strong>{name}</strong><span>{counts.Completed||0}/{counts.total||0}</span></div><Progress value={counts.total?(counts.Completed||0)/counts.total*100:0}/></div>)}
        {!Object.keys(entries).length&&<Empty>No tasks in this group.</Empty>}</section>)}</div>
  </>;
}
export function JournalPage({data,edit,mutate}:{data:Workspace;edit:(entry?:Journal)=>void;mutate:Mutate}) {
  const [query,setQuery]=useState('');
  const [remove,setRemove]=useState<Journal|null>(null);
  const entries=data.journal.filter(entry=>[entry.title,entry.understood,entry.notes,entry.exercises].some(text=>text.toLowerCase().includes(query.toLowerCase())));
  return <><Heading title="Learning Journal" action={<Button className="primary" onClick={()=>edit()}><Plus size={17}/> New entry</Button>}/>
    <div className="filters"><label className="inline-search"><Search size={16}/><input aria-label="Find journal entries" placeholder="Find entries…" value={query} onChange={e=>setQuery(e.target.value)}/></label>
      <Button onClick={()=>void mutate('file',{action:'journal_export'})}><Download size={17}/> Export</Button></div>
    <div className="project-grid">{entries.map(entry=><article className="surface journal-card" key={entry.id}>
      <p className="date-line">{dayLabel(entry.day,{month:'short',day:'numeric',year:'numeric'})} · {entry.minutes} min</p>
      <h2>{entry.title}</h2><p>{entry.understood||entry.notes||entry.exercises}</p>
      <div className="row-actions"><Button onClick={()=>edit(entry)}><Pencil size={15}/> Edit</Button><Button className="danger-text" onClick={()=>setRemove(entry)}><Trash2 size={15}/> Delete</Button></div>
    </article>)}</div>
    {!entries.length&&<Empty>No journal entries match.</Empty>}
    {remove&&<Confirm title="Delete journal entry?" onClose={()=>setRemove(null)}
      action={async()=>{await mutate('delete_journal',{identifier:remove.id},'Entry deleted');setRemove(null);}}>{remove.title}</Confirm>}
  </>;
}
export function RoadmapsPage({data,actions}:{data:Workspace;actions:RowActions}) {
  const [edit,setEdit]=useState<{item?:{id:number;title:string;description?:string};phase?:boolean;roadmap?:number}|null>(null);
  return <><Heading title="Roadmaps" action={<Button className="primary" onClick={()=>setEdit({})}><Plus size={17}/> New roadmap</Button>}/>
    <div className="project-grid">{data.roadmaps.map(roadmap=><section className="surface roadmap-card" key={roadmap.id}>
      <h2>{roadmap.title}</h2><p>{roadmap.description}</p><div className="row-actions">
        <Button onClick={()=>setEdit({item:roadmap})}><Pencil size={15}/> Edit</Button><Button onClick={()=>setEdit({phase:true,roadmap:roadmap.id})}><Plus size={15}/> Phase</Button>
      </div>{data.phases.filter(phase=>phase.roadmap_id===roadmap.id).map(phase=><details key={phase.id}>
        <summary>{phase.title}</summary><Button className="subtle" onClick={()=>setEdit({item:phase,phase:true,roadmap:roadmap.id})}>Edit phase</Button>
        {data.tasks.filter(task=>task.phase_id===phase.id).map(task=><TaskLine key={taskKey(task)} task={task} onOpen={()=>actions.onTask(task)} onToggle={()=>actions.toggle(task)}/>)}
      </details>)}</section>)}</div>
    {edit&&<Modal title={edit.phase?'Save phase':'Save roadmap'} onClose={()=>setEdit(null)}><form onSubmit={async event=>{
      const values=read(event);await actions.mutate('roadmap',{identifier:edit.item?.id,phase:!!edit.phase,values:{...values,roadmap_id:edit.roadmap}},'Saved');setEdit(null);}}>
      <div className="form-body"><Field label="Name"><input name="title" required defaultValue={edit.item?.title}/></Field><Field label="Description"><textarea name="description" defaultValue={edit.item?.description}/></Field></div>
      <footer><Button type="submit" className="primary">Save</Button></footer>
    </form></Modal>}
  </>;
}
