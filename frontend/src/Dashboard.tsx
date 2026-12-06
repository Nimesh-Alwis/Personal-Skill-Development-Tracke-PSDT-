import { tagline } from './branding';
import { useEffect, useMemo, useState, type ComponentProps, type ReactNode } from 'react';
import { Activity, ArrowDown, ArrowDownRight, ArrowRight, ArrowUp, ArrowUpRight, CalendarDays, ChartNoAxesColumn, ChevronLeft, ChevronRight, Clock3, Flame, Focus, FolderKanban, GripVertical, ListTodo, Pause, Play, Plus, RefreshCw, SlidersHorizontal, Square, Target, VolumeX } from 'lucide-react';
import { motion } from 'motion/react';
import { call, clock, dayLabel, minutes, monthCells, toDate, type CalendarData, type Day, type Task, type Timer, type Workspace } from './data';
import { Button, Empty, Progress, TaskLine } from './ui';
import { FeaturedQuote } from './Quotes';

export type Go = (page:string, scope?:string) => void;
const ids=['capacity','productive','progress','weekly','focus','priorities','projects','calendar','upcoming','completed'] as const;
type Id=typeof ids[number];
const titles:Record<Id,string>={capacity:'Daily work capacity',productive:'Productive time',progress:'Overall progress',weekly:'Weekly productivity',focus:'Focus timer',priorities:"Today’s priorities",projects:'Projects',calendar:'Calendar',upcoming:'Upcoming deadlines',completed:'Recently completed'};
type Layout={order:Id[]; hidden:Id[]};

function readLayout(value:string|undefined):Layout {
  try {
    const saved=JSON.parse(value||'{}') as Partial<Layout>;
    const order=Array.isArray(saved.order) ? [...new Set(saved.order.filter(id=>ids.includes(id)))] : [];
    return {order:[...order,...ids.filter(id=>!order.includes(id))],hidden:Array.isArray(saved.hidden)?saved.hidden.filter(id=>ids.includes(id)):[]};
  } catch {return {order:[...ids],hidden:[]};}
}
function CardHeader({icon,title,action}:{icon:ReactNode;title:string;action?:ReactNode}) {
  return <div className="card-heading"><div><span className="card-icon">{icon}</span><h2>{title}</h2></div>{action}</div>;
}
function Jump({label,onClick}:{label:string;onClick:()=>void}) {
  return <Button className="icon subtle" onClick={onClick} aria-label={label}><ArrowUpRight size={17}/></Button>;
}
export function WeekChart({days,today}:{days:Day[];today:string}) {
  const [selected,setSelected]=useState<string|null>(null);
  const focus=days.find(item=>item.day===selected)||days.find(item=>item.day===today)||days[0];
  const ceiling=Math.max(60,...days.map(item=>Math.max(item.seconds/60,item.target)));
  return <div className="week-chart">
    <div className="chart-caption"><span><i/> Productive time</span><strong>{focus?dayLabel(focus.day,{weekday:'short'}):'Week'} · {minutes((focus?.seconds||0)/60)}</strong></div>
    <div className="chart-body">
      <div className="chart-scale" aria-hidden="true"><span>{Math.ceil(ceiling/60)}h</span><span>{Math.round(ceiling/120)}h</span><span>0h</span></div>
      <div className="chart-bars">{days.map(day=><button type="button" key={day.day}
        className={`chart-day ${focus?.day===day.day?'chart-day--active':''}`}
        onClick={()=>setSelected(day.day)} aria-pressed={focus?.day===day.day}
        aria-label={`${dayLabel(day.day,{weekday:'long'})}: ${minutes(day.seconds/60)} logged, target ${minutes(day.target)}`}>
        <span className="chart-track">
          <span className="chart-target" style={{height:`${day.target/ceiling*100}%`}}/>
          {day.seconds>0&&<motion.span className="chart-fill" initial={{height:0}} animate={{height:`${day.seconds/60/ceiling*100}%`}}/>}
          {day.seconds===0&&<span className="chart-zero"/>}
        </span><span className="chart-day-name">{dayLabel(day.day,{weekday:'short'})}</span>
      </button>)}</div>
    </div>
  </div>;
}
export function TimerControls({timer,control,showPreset=false}:{timer:Timer;control:(action:string,minutes?:number)=>void;showPreset?:boolean}) {
  const [length,setLength]=useState(25);
  const seconds=timer.state!=='idle'&&timer.limit?Math.max(timer.limit-timer.elapsed,0):timer.state==='idle'?length*60:timer.elapsed;
  return <>
    <div className="timer-digits">{clock(seconds)}</div>
    <div className="timer-sub">{timer.task || (timer.kind==='Break'&&timer.state!=='idle'?'Break session':timer.state==='running'?'Focus session in progress':timer.state==='paused'?'Session paused':length?`${length}-minute focus session`:'Open timer')}</div>
    {showPreset&&timer.state==='idle'&&<label className="timer-preset">Preset
      <select value={length} onChange={event=>setLength(Number(event.target.value))}>
        <option value={25}>25 min</option><option value={50}>50 min</option><option value={90}>90 min</option><option value={0}>Open timer</option>
      </select>
    </label>}
    {timer.state!=='idle'&&timer.limit>0&&<Progress value={timer.elapsed/timer.limit*100} label="Focus session progress"/>}
    <div className="timer-actions">
      <Button className="primary" onClick={()=>control(timer.state==='running'?'pause':timer.state==='paused'?'resume':'start',length)}>
        {timer.state==='running'?<Pause size={16}/>:<Play size={16}/>}
        {timer.state==='running'?'Pause':timer.state==='paused'?'Resume':'Start focus'}
      </Button>
      {timer.state!=='idle'&&<Button className="icon" aria-label="Stop timer" onClick={()=>control('stop')}><Square size={16}/></Button>}
    </div>
  </>;
}
function MiniCalendar({data,onSelect}:{data:Workspace;onSelect:(day:string)=>void}) {
  const [month,setMonth]=useState(data.today);
  const [calendar,setCalendar]=useState<CalendarData>({days:{},blocks:[]});
  const days=useMemo(()=>monthCells(month),[month]);
  useEffect(()=>{
    let active=true;
    call<CalendarData>('calendar',{first:days[0],last:days[days.length-1]})
      .then(next=>{if(active)setCalendar(next);})
      .catch(()=>{if(active)setCalendar({days:{},blocks:[]});});
    return()=>{active=false;};
  },[days,data]);
  const shift=(direction:number)=>{
    const day=toDate(month.slice(0,7)+'-01');day.setMonth(day.getMonth()+direction);
    setMonth(`${day.getFullYear()}-${String(day.getMonth()+1).padStart(2,'0')}-01`);
  };
  return <div className="mini-calendar">
    <div className="mini-month"><strong>{dayLabel(month,{month:'long',year:'numeric'})}</strong><div>
      <Button className="icon subtle" onClick={()=>shift(-1)} aria-label="Previous month"><ChevronLeft size={16}/></Button>
      <Button className="icon subtle" onClick={()=>shift(1)} aria-label="Next month"><ChevronRight size={16}/></Button>
    </div></div>
    <div className="mini-grid">
      {['M','T','W','T','F','S','S'].map((name,index)=><span key={index} className="muted">{name}</span>)}
      {days.map(day=>{
        const hasWork=Boolean(calendar.days[day]?.length||calendar.blocks.some(block=>block.day===day));
        return <button type="button" key={day} className={`${day===data.today?'current ':''}${day.slice(0,7)!==month.slice(0,7)?'outside':''}`}
          onClick={()=>onSelect(day)} aria-label={dayLabel(day,{weekday:'long',month:'long',day:'numeric'})+(hasWork?', scheduled items':'')}>
          {Number(day.slice(-2))}{hasWork&&<i/>}
        </button>;
      })}
    </div>
  </div>;
}
interface DashboardProps {
  data:Workspace;timer:Timer;go:Go; onTask:(task?:Task)=>void; toggle:(task:Task)=>void;
  onTimer:(action:string,duration?:number)=>void; persist:(settings:Record<string,string>)=>void;
  onCalendar:(day:string)=>void; onCapacity:()=>void; onProject:(id:number)=>void;
  quotes:ComponentProps<typeof FeaturedQuote>['quotes']; refreshing:boolean; onRefresh:()=>void;
}
export default function Dashboard({data,timer,go,onTask,toggle,onTimer,persist,onCalendar,onCapacity,onProject,quotes,refreshing,onRefresh}:DashboardProps) {
  const [editing,setEditing]=useState(false);
  const [dragging,setDragging]=useState<Id|null>(null);
  const [drop,setDrop]=useState<Id|null>(null);
  const [layout,setLayout]=useState(()=>readLayout(data.settings.react_dashboard_layout));
  const update=(next:Layout)=>{setLayout(next);persist({react_dashboard_layout:JSON.stringify(next)});};
  const move=(from:Id,to:Id)=>{
    if(from===to)return;
    const order=[...layout.order]; const target=order.indexOf(to);
    order.splice(order.indexOf(from),1); order.splice(target,0,from);
    update({...layout,order});
  };
  const target=data.target;
  const actual=Math.floor(data.worked/60);
  const total=data.totals.total||0, completed=data.totals.Completed||0;
  const percent=total?Math.round(completed/total*100):0;
  const active=data.projects.filter(project=>!project.is_muted&&!project.archived&&!['Completed','On Hold'].includes(project.status));
  const priorities=data.todayTasks.filter(task=>task.status!=='Completed').slice(0,5);
  const dueDays=[...new Set(data.upcoming.map(row=>row.due_date))].filter(Boolean);
  const renderRows=(rows:Task[],empty:string)=>rows.length?<div className="mini-tasks">{rows.map(task=>
    <TaskLine key={`${task.id}:${task.occurrence}`} task={task} onOpen={()=>onTask(task)} onToggle={()=>toggle(task)}/>
  )}</div>:<Empty>{empty}</Empty>;
  const view=(label:string,onClick:()=>void)=><Jump label={label} onClick={onClick}/>;
  const bodies:Record<Id,ReactNode>={
    capacity:<><CardHeader icon={<Target size={17}/>} title={titles.capacity} action={view('Edit work capacity',onCapacity)}/>
      <div className="big-value">{minutes(target)}</div><div className="capacity-summary">{minutes(Math.max(0,target-actual))} remaining</div>
      <Progress value={target?actual/target*100:0} label="Work capacity used"/>
      <div className="card-foot"><span>{minutes(actual)} used</span><span>{target?`${Math.round(actual/target*100)}% of target`:'No target set'}</span></div></>,
    productive:<><CardHeader icon={<Clock3 size={17}/>} title={titles.productive} action={view('Open time tracker',()=>go('Time Tracker'))}/>
      <div className="big-value">{minutes(actual)}</div><p className="muted">Logged today</p>
      <div className="inline-detail"><Activity size={15}/><span>{minutes(data.weekly.reduce((sum,day)=>sum+day.seconds,0)/60)} this week</span></div></>,
    progress:<><CardHeader icon={<ChartNoAxesColumn size={17}/>} title={titles.progress} action={view('Open completed tasks',()=>go('All Tasks','active_completed'))}/>
      <div className="progress-overview"><div><div className="big-value">{percent}%</div><p className="muted">{completed} of {total} completed</p></div>
      <div className="progress-ring" style={{background:`conic-gradient(var(--accent) ${percent}%,var(--track) 0)`}}><div><CheckMark/></div></div></div>
      <div className="progress-links"><button onClick={()=>go('All Tasks','total')}>{total} total</button><button onClick={()=>go('All Tasks','pending')}>{(data.totals['Not Started']||0)+(data.totals['On Hold']||0)} pending</button></div></>,
    weekly:<><CardHeader icon={<Activity size={17}/>} title={titles.weekly} action={view('Open analytics',()=>go('Analytics'))}/>
      <WeekChart days={data.weekly} today={data.today}/></>,
    focus:<><CardHeader icon={<Focus size={17}/>} title={titles.focus} action={view('Open Focus Mode',()=>go('Focus Mode'))}/>
      <TimerControls timer={timer} control={onTimer}/></>,
    priorities:<><CardHeader icon={<ListTodo size={17}/>} title={titles.priorities} action={view('Open Today',()=>go('Today'))}/>
      {renderRows(priorities,'Nothing left on today’s list.')}</>,
    projects:<><CardHeader icon={<FolderKanban size={17}/>} title={titles.projects} action={view('Open active projects',()=>go('Projects','active'))}/>
      <div className="project-totals"><button onClick={()=>go('Projects','active')}><strong>{data.counts['Active projects']||0}</strong> active</button>
      <button onClick={()=>go('Projects','muted')}><VolumeX size={15}/> {data.counts.Muted||0} muted</button></div>
      {active.slice(0,3).map(project=><button className="project-link" key={project.id} onClick={()=>onProject(project.id)}>
        <i style={{background:project.color||'var(--accent)'}}/>{project.title}<ArrowRight size={15}/>
      </button>)}</>,
    calendar:<><CardHeader icon={<CalendarDays size={17}/>} title={titles.calendar} action={view('Open calendar',()=>go('Calendar'))}/>
      <MiniCalendar data={data} onSelect={onCalendar}/></>,
    upcoming:<><CardHeader icon={<Flame size={17}/>} title={titles.upcoming} action={view('Open upcoming tasks',()=>go('Upcoming'))}/>
      {renderRows(data.upcoming.slice(0,5),'No upcoming deadlines.')}
      {dueDays.length>0&&<p className="card-foot">Next deadline · {dayLabel(dueDays[0])}</p>}</>,
    completed:<><CardHeader icon={<CheckMark/>} title={titles.completed} action={view('Open completed tasks',()=>go('Completed'))}/>
      {renderRows(data.recent.slice(0,5),'Completed tasks will appear here.')}</>,
  };
  return <>
    <header className="dashboard-hero"><div className="min-w-0"><p className="date-line"><CalendarDays size={15}/>{dayLabel(data.today,{weekday:'long',month:'long',day:'numeric',year:'numeric'})}</p>
      <h1>{tagline.slice(0,-1)}<span>.</span></h1></div>
      <FeaturedQuote quotes={quotes}/>
      <Button className="primary hero-add" onClick={()=>onTask()}><Plus size={19}/> Quick add task <kbd>Ctrl N</kbd></Button>
    </header>
    <div className="dashboard-tools"><div className="quick-scopes">
      <Button className="subtle" onClick={()=>go('All Tasks','Due today')}>{data.counts['Due today']||0} due today</Button>
      <Button className="subtle danger-text" onClick={()=>go('Overdue')}><ArrowDownRight size={15}/>{data.counts.Overdue||0} overdue</Button>
      <Button className="subtle" onClick={()=>go('All Tasks','Critical')}>{data.counts.Critical||0} critical</Button>
    </div><div className="dashboard-actions">
      <Button onClick={onRefresh} disabled={refreshing} aria-label="Refresh dashboard" aria-busy={refreshing}>
        <RefreshCw size={16} className={refreshing?'refreshing-icon':undefined}/>{refreshing?'Refreshing…':'Refresh'}
      </Button>
      <Button onClick={()=>setEditing(!editing)} aria-pressed={editing}><SlidersHorizontal size={16}/>{editing?'Finish layout':'Customize'}</Button>
    </div></div>
    {editing&&<section className="surface customize-panel" aria-label="Customize dashboard">
      <div className="customize-head"><strong>Dashboard layout</strong><Button onClick={()=>update({order:[...ids],hidden:[]})}>Reset layout</Button></div>
      <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{layout.order.map((id,index)=><li key={id}>
        <label><input type="checkbox" checked={!layout.hidden.includes(id)} onChange={e=>update({...layout,hidden:e.target.checked?layout.hidden.filter(item=>item!==id):[...layout.hidden,id]})}/>{titles[id]}</label>
        <Button className="icon subtle" disabled={!index} aria-label={`Move ${titles[id]} earlier`} onClick={()=>move(id,layout.order[index-1])}><ArrowUp size={14}/></Button>
        <Button className="icon subtle" disabled={index===ids.length-1} aria-label={`Move ${titles[id]} later`} onClick={()=>move(id,layout.order[index+1])}><ArrowDown size={14}/></Button>
      </li>)}</ul>
    </section>}
    <div className="bento-grid">
      {layout.order.filter(id=>!layout.hidden.includes(id)).map(id=><motion.section layout={editing} key={id} className={`surface bento-card bento-${id} ${drop===id?'drop-target':''}`}
        onDragOver={e=>{if(dragging){e.preventDefault();setDrop(id);}}}
        onDrop={e=>{e.preventDefault();if(dragging)move(dragging,id);setDragging(null);setDrop(null);}}>
        {editing&&<span className="drag-handle" aria-label={`Drag ${titles[id]}`} draggable
          onDragStart={e=>{e.dataTransfer.setData('text/plain',id);e.dataTransfer.effectAllowed='move';setDragging(id);}}
          onDragEnd={()=>{setDragging(null);setDrop(null);}}><GripVertical size={16}/></span>}
        {bodies[id]}
      </motion.section>)}
    </div>
  </>;
}
function CheckMark(){return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg>;}
