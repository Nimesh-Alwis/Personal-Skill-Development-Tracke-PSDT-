import { fullName, productName, tagline } from './branding';
import { lazy, Suspense, useCallback, useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { AnimatePresence, motion, MotionConfig } from 'motion/react';
import { Archive, ArrowRight, Bell, BookOpen, CalendarDays, ChartNoAxesColumn, Check, CheckCheck, ChevronDown, CircleAlert, Clock3, Command, Focus, FolderKanban, Gauge, LayoutDashboard, ListTodo, Moon, PanelLeftClose, PanelLeftOpen, Plus, Repeat2, Search, Settings2, Sun, X } from 'lucide-react';
import logo from '../../cyber_mission/assets/toodle-ui.png?url';
import Dashboard from './Dashboard';
import { call, ready, type Journal, type Notice, type Project, type Task, type TimeEntry, type Timer, type Workspace } from './data';
import { ImportEditor, JournalEditor, ProjectEditor, TaskEditor, TimeEditor, type Mutate } from './Editors';
import { AnalyticsPage, CalendarPage, FocusPage, JournalPage, ProjectsPage, TasksPage, TimePage } from './Pages';
import { CapacityEditor, HabitsPage, ReviewPage, SettingsPage } from './Settings';
import { AnimatedQuote, useDashboardQuotes } from './Quotes';
import { Button, Empty, Modal } from './ui';
import './styles.css';

const RoadmapWorkspace = lazy(() => import('./roadmap/RoadmapWorkspace'));

const navigation = [
  ['Workspace', [['Dashboard',LayoutDashboard],['Today',Gauge],['All Tasks',ListTodo],['Calendar',CalendarDays],['Projects',FolderKanban]]],
  ['Productivity', [['Upcoming',Clock3],['Overdue',CircleAlert],['Focus Mode',Focus],['Time Tracker',Clock3],['Analytics',ChartNoAxesColumn]]],
  ['Library', [['Roadmaps',LayoutDashboard],['Habits',Repeat2],['Learning Journal',BookOpen],['Completed',CheckCheck],['Archive',Archive],['Daily Review',Check]]],
] as const;
const pages = navigation.flatMap(([,group])=>group.map(([name])=>name));
type Route={page:string;scope?:string;project?:number;serial:number};
type Editor = {kind:'task';task?:Task;day?:string;project?:number}
  |{kind:'project';project?:Project}|{kind:'journal';entry?:Journal}|{kind:'time';entry?:TimeEntry}
  |{kind:'import'|'capacity'|'palette'|'notifications'};
const initialTimer:Timer={state:'idle',elapsed:0,limit:0,kind:'Work',task:'',task_id:null,recoverable:null};
const scopes:Record<string,string>={Today:'Today',Upcoming:'Upcoming',Overdue:'Overdue',Completed:'completed',Archive:'archive'};

function App() {
  const [data,setData]=useState<Workspace|null>(null);
  const [timer,setTimer]=useState<Timer>(initialTimer);
  const [error,setError]=useState('');
  const [refreshing,setRefreshing]=useState(false);
  const [toast,setToast]=useState('');
  const [route,setRoute]=useState<Route>({page:'Dashboard',serial:0});
  const [editor,setEditor]=useState<Editor|null>(null);
  const [day,setDay]=useState('');
  const [collapsed,setCollapsed]=useState(false);
  const [notes,setNotes]=useState<Notice[]>([]);
  const main=useRef<HTMLElement>(null);
  const noticeJob=useRef<number|undefined>(undefined);
  const timerState=useRef<Timer['state']>('idle');
  const request=useRef(0);
  const booted=useRef(false);
  const notify=useCallback((message:string)=>{
    window.clearTimeout(noticeJob.current);
    setToast(message);
    noticeJob.current=window.setTimeout(()=>setToast(''),5000);
  },[]);
  async function refresh() {
    const stamp=++request.current;
    const state=await call<Workspace>('workspace');
    if(stamp!==request.current)return;
    setData(state);
    setDay(value=>value||state.today);
    setTimer(state.timer);
    timerState.current=state.timer.state;
    if(!booted.current){
      booted.current=true;
      const label=({'Progress Analytics':'Analytics','Completed Tasks':'Completed'}[state.settings.startup_page]||state.settings.startup_page);
      if(pages.some(page=>page===label)||label==='Settings')setRoute({page:label,serial:0});
    }
  }
  async function refreshDashboard() {
    setRefreshing(true);
    try {
      await refresh();
      notify('Dashboard refreshed');
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setRefreshing(false);
    }
  }
  const mutate:Mutate=async <T,>(operation:string,payload:object={},message?:string)=>{
    try{
      const value=await call<T>(operation,payload);
      if(operation==='timer'&&value&&typeof value==='object'&&'state' in value){
        const updated=value as unknown as Timer;
        setTimer(updated);timerState.current=updated.state;
      }
      await refresh();
      if(message)notify(message);
      else if(operation==='file'&&value&&typeof value==='object'&&'name' in value)notify('File saved');
      return value;
    }catch(error){
      notify(error instanceof Error?error.message:String(error));
      throw error;
    }
  };
  useEffect(()=>{
    let alive=true;
    function start(){ready().then(()=>refresh()).catch(reason=>{if(alive)setError(reason.message);});}
    start();
    let polls=0;
    const interval=window.setInterval(()=>{
      if(typeof window.pywebview?.api?.call!=='function')return;
      call<Timer>('timer',{action:'read'}).then(next=>{
        if(!alive)return;
        if(timerState.current==='running'&&next.state==='idle')void refresh().catch(()=>{});
        timerState.current=next.state;
        setTimer(next);
        if(++polls%45===0)void refresh().catch(()=>{});
      }).catch(()=>{});
    },1000);
    const failed=(event:PromiseRejectionEvent)=>{event.preventDefault();};
    const reminder=(event:Event)=>notify((event as CustomEvent<string>).detail);
    const trayCommand=(event:Event)=>{
      const command=(event as CustomEvent<string>).detail;
      switch(command){
        case 'dashboard': go('Dashboard');break;
        case 'quick': setEditor({kind:'task'});break;
        case 'focus':
          go('Focus Mode');
          if(timerState.current==='idle')void mutate('timer',{action:'start',minutes:25});
          break;
        case 'urgent': go('All Tasks','Critical');break;
        case 'timer': go('Focus Mode');break;
        case 'notifications':
          void call<Workspace>('workspace').then(workspace=>mutate('settings',
            {values:{desktop_reminders:workspace.settings.desktop_reminders==='1'?'0':'1'}},
            workspace.settings.desktop_reminders==='1'?'Reminders paused':'Reminders resumed'));
          break;
      }
    };
    window.addEventListener('unhandledrejection',failed);
    window.addEventListener('toodle-reminder',reminder);
    window.addEventListener('toodle-tray',trayCommand);
    return()=>{
      alive=false;
      window.clearInterval(interval);
      window.removeEventListener('unhandledrejection',failed);
      window.removeEventListener('toodle-reminder',reminder);
      window.removeEventListener('toodle-tray',trayCommand);
    };
  },[]);
  function go(page:string,scope?:string) {
    setRoute(current=>({page,scope,project:scope?.startsWith('project:')?Number(scope.split(':')[1]):undefined,serial:current.serial+1}));
    if(window.innerWidth<790)setCollapsed(true);
  }
  function jumpProject(project:number){setRoute(current=>({page:'Projects',project,serial:current.serial+1}));}
  useEffect(()=>{main.current?.scrollTo(0,0);},[route.serial]);
  useEffect(()=>{
    const keyboard=(event:KeyboardEvent)=>{
      if(!(event.ctrlKey||event.metaKey))return;
      const key=event.key.toLowerCase();
      if(key==='k'||key==='n'){
        event.preventDefault();
        setEditor(key==='k'?{kind:'palette'}:{kind:'task'});
      } else if(!['INPUT','TEXTAREA','SELECT'].includes((event.target as HTMLElement)?.tagName)){
        if(key==='z'||key==='y'){
          event.preventDefault();void mutate('undo',{redo:key==='y'},key==='y'?'Task change restored':'Task change undone');
        }
      }
    };
    window.addEventListener('keydown',keyboard);
    return()=>window.removeEventListener('keydown',keyboard);
  },[]);
  const onTask=(task?:Task,scheduled?:string,project?:number)=>{
    const template=task&&!task.occurrence?(data?.tasks.find(item=>item.id===task.id)??task):task;
    setEditor({kind:'task',task:template,day:scheduled,project});
  };
  const toggle=(task:Task)=>void mutate('task',{action:'complete',identifier:task.id,occurrence:task.occurrence,done:task.status!=='Completed'},task.status==='Completed'?'Task reopened':'Task completed');
  const control=(action:string,length?:number,task?:number)=>void mutate('timer',{action,minutes:length||0,task_id:task});
  const close=()=>setEditor(null);
  const actions={onTask,toggle,mutate,notify};
  const mode=data?.settings.theme==='Light'?'Light':'Dark';
  const reduce=data?.settings.react_reduced_motion==='1';
  const custom:CSSProperties={};
  if(data?.settings.custom_palette){
    try {
      const palette=JSON.parse(data.settings.custom_palette)[mode] as Record<string,string>|undefined;
      const map:Record<string,string>={background:'bg',sidebar:'sidebar',card:'surface',field:'field',border:'border',text:'text',muted:'muted',accent:'accent'};
      if(palette)for(const [key,value] of Object.entries(palette)){if(map[key]&&/^#[0-9a-f]{6}$/i.test(value))Object.assign(custom,{[`--${map[key]}`]:value});}
    }catch{}
  }
  if(data)Object.assign(custom,{'--ui-scale':Math.min(22,Math.max(11,Number(data.settings.font_size)||14))/14});
  const current=route.page;
  const workspaceName=data?.settings.display_name?.trim() || productName;
  const quotes=useDashboardQuotes(Boolean(data)&&current==='Dashboard',reduce);
  useEffect(()=>{document.title=workspaceName===productName?fullName:workspaceName;},[workspaceName]);
  let content:ReactNode=null;
  if(data){
    switch(current){
      case 'Dashboard': content=<Dashboard data={data} timer={timer} go={go} onTask={onTask} toggle={toggle} onTimer={control}
        quotes={quotes} refreshing={refreshing} onRefresh={()=>void refreshDashboard()}
        persist={values=>void mutate('settings',{values})} onCalendar={date=>{setDay(date);go('Calendar');}} onCapacity={()=>setEditor({kind:'capacity'})} onProject={jumpProject}/>;break;
      case 'Projects': content=<ProjectsPage data={data} scope={route.scope||''} selected={route.project} go={go} actions={actions}
        edit={project=>setEditor({kind:'project',project})} onImport={()=>setEditor({kind:'import'})}/>;break;
      case 'Calendar': content=<CalendarPage data={data} day={day||data.today} setDay={setDay} actions={actions}/>;break;
      case 'Focus Mode':content=<FocusPage data={data} timer={timer} control={control}/>;break;
      case 'Time Tracker':content=<TimePage data={data} act={mutate} edit={entry=>setEditor({kind:'time',entry})}/>;break;
      case 'Analytics':content=<AnalyticsPage data={data}/>;break;
      case 'Learning Journal':content=<JournalPage data={data} mutate={mutate} edit={entry=>setEditor({kind:'journal',entry})}/>;break;
      case 'Settings':content=<SettingsPage data={data} mutate={mutate}/>;break;
      case 'Roadmaps':content=<Suspense fallback={<p className="empty">Opening Roadmaps…</p>}><RoadmapWorkspace data={data} actions={actions} timer={timer} openProject={jumpProject}
        view={route.scope?.startsWith('view:')?Number(route.scope.slice(5)):undefined}/></Suspense>;break;
      case 'Habits':content=<HabitsPage data={data} toggle={toggle} open={onTask}/>;break;
      case 'Daily Review':content=<ReviewPage data={data} mutate={mutate}/>;break;
      default:content=<TasksPage data={data} page={current} scope={route.project?'project':route.scope||scopes[current]||'all'} project={route.project} actions={actions}/>;
    }
  }
  async function notifications(){
    try{setNotes(await call<Notice[]>('notifications'));setEditor({kind:'notifications'});}
    catch(reason){notify(String(reason));}
  }
  return <MotionConfig reducedMotion={reduce?'always':'user'}><div className={`app ${collapsed?'sidebar-collapsed':''}`} data-theme={mode.toLowerCase()} data-reduced-motion={reduce} style={custom}>
    <aside className="sidebar" aria-label="Workspace navigation">
      <button type="button" className="brand" onClick={()=>go('Dashboard')} aria-label={`${workspaceName} home`} title={workspaceName}><img src={logo} alt="" width="41" height="41"/>
        <span><strong>{workspaceName}</strong><small>{tagline}</small></span></button>
      <nav>{navigation.map(([name,items])=><section className="nav-section" key={name}>
        <h2>{name}</h2>{items.map(([name,Icon])=>{
          const count=name==='Today'?data?.counts['Due today']:name==='Overdue'?data?.counts.Overdue:undefined;
          return <button key={name} type="button" className={`nav-item ${current===name?'active':''}`} onClick={()=>go(name)}
            title={name} aria-label={name} aria-current={current===name?'page':undefined}><Icon size={18}/><span>{name}</span>{!!count&&<small>{count}</small>}</button>;
        })}
      </section>)}</nav>
      <div className="sidebar-bottom">
        <button type="button" className={`nav-item ${current==='Settings'?'active':''}`} title="Settings" aria-label="Settings" onClick={()=>go('Settings')}><Settings2 size={18}/><span>Settings</span></button>
        <button type="button" className="nav-item" title={collapsed?'Expand sidebar':'Collapse sidebar'} aria-label={collapsed?'Expand sidebar':'Collapse sidebar'} onClick={()=>setCollapsed(!collapsed)}>
          {collapsed?<PanelLeftOpen size={18}/>:<PanelLeftClose size={18}/>}<span>Collapse sidebar</span>
        </button>
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="location"><span>Workspace</span><span className="divider">/</span><strong>{current}</strong></div>
        {data&&current==='Dashboard'&&<blockquote className="topbar-quote"><AnimatedQuote text={quotes.topQuote} reduced={quotes.reduced}/></blockquote>}
        <div className="top-actions"><Button className="search-trigger" onClick={()=>setEditor({kind:'palette'})}><Search size={17}/><span>Search workspace</span><kbd>Ctrl K</kbd></Button>
          <Button className="icon subtle" aria-label={mode==='Dark'?'Use light theme':'Use dark theme'} onClick={()=>void mutate('settings',{values:{theme:mode==='Dark'?'Light':'Dark'}})}>{mode==='Dark'?<Sun size={18}/>:<Moon size={18}/>}</Button>
          <Button className="icon subtle" aria-label="Notifications" onClick={()=>void notifications()}><Bell size={18}/></Button>
        </div>
      </header>
      <main ref={main} id="workspace-content">
        {data?<AnimatePresence mode="wait" initial={false}><motion.div key={route.serial} className={current==='Roadmaps'?'content rm-content':'content'} initial={{opacity:0,y:current==='Roadmaps'?0:8}} animate={{opacity:1,y:0}} exit={{opacity:0,y:current==='Roadmaps'?0:-4}} transition={{duration:.16}}>{content}</motion.div></AnimatePresence>:
          <div className="startup"><img src={logo} alt="" width="58" height="58"/><h1>{productName}</h1><p>{tagline}</p><p>{error||'Opening your workspace…'}</p>{error&&<Button onClick={()=>window.location.reload()}>Retry</Button>}</div>}
      </main>
      {timer.state!=='idle'&&current!=='Focus Mode'&&<div className="timer-dock"><span>{timer.task||timer.kind}</span><Button onClick={()=>go('Focus Mode')}><Focus size={16}/> Resume view</Button></div>}
    </div>
    {data&&editor?.kind==='task'&&<TaskEditor task={editor.task} day={editor.day} project={editor.project} data={data} mutate={mutate} onClose={close}/>}
    {data&&editor?.kind==='project'&&<ProjectEditor project={editor.project} data={data} mutate={mutate} onClose={close}/>}
    {data&&editor?.kind==='journal'&&<JournalEditor entry={editor.entry} data={data} mutate={mutate} onClose={close}/>}
    {data&&editor?.kind==='time'&&<TimeEditor entry={editor.entry} data={data} mutate={mutate} onClose={close}/>}
    {data&&editor?.kind==='import'&&<ImportEditor data={data} mutate={mutate} notify={notify} onClose={close}/>}
    {data&&editor?.kind==='capacity'&&<CapacityEditor data={data} mutate={mutate} onClose={close}/>}
    {data&&editor?.kind==='palette'&&<Palette data={data} go={go} close={close} task={onTask} project={jumpProject} journal={entry=>setEditor({kind:'journal',entry})}/>}
    {editor?.kind==='notifications'&&<Modal title="Notifications" onClose={close}><div className="form-body">
      {!notes.length&&<Empty>No active reminders.</Empty>}
      {notes.map(note=><div className="data-row" key={note.id}><div><strong>{note.title}</strong><small>{note.fire_at.replace('T',' ')}</small></div>
        {['snooze','dismiss'].map(action=><Button key={action} onClick={async()=>{await mutate('reminder_action',{identifier:note.id,action});setNotes(await call<Notice[]>('notifications'));}}>{action}</Button>)}
      </div>)}</div></Modal>}
    {toast&&<div className="toast" role="status"><span>{toast}</span><Button className="icon subtle" onClick={()=>setToast('')} aria-label="Dismiss message"><X size={16}/></Button></div>}
  </div></MotionConfig>;
}
function Palette({data,go,close,task,project,journal}:{data:Workspace;go:(page:string)=>void;close:()=>void;task:(row?:Task)=>void;project:(id:number)=>void;journal:(entry:Journal)=>void}) {
  const [query,setQuery]=useState('');
  const [position,setPosition]=useState(0);
  const word=query.trim().toLowerCase();
  const matches=(...fields:(string|undefined|null)[])=>fields.some(field=>field?.toLowerCase().includes(word));
  const options=[
    {key:'add',title:'Quick add task',type:'Action',run:()=>task()},
    ...[...pages,'Settings'].map(page=>({key:`page-${page}`,title:`Open ${page}`,type:'Page',run:()=>go(page)})),
    ...(word?data.tasks.filter(row=>matches(row.title,row.notes,row.tags,row.project)).slice(0,14).map(row=>({key:`task-${row.id}`,title:row.title,type:'Task',run:()=>task(row)})):[]),
    ...(word?data.projects.filter(row=>matches(row.title,row.description)).slice(0,10).map(row=>({key:`project-${row.id}`,title:row.title,type:'Project',run:()=>project(row.id)})):[]),
    ...(word?data.journal.filter(row=>matches(row.title,row.understood)).slice(0,10).map(row=>({key:`entry-${row.id}`,title:row.title,type:'Journal',run:()=>journal(row)})):[]),
  ].filter(row=>matches(row.title)||!['Page','Action'].includes(row.type)).slice(0,26);
  const execute=(index:number)=>{const option=options[index];if(option){close();option.run();}};
  return <Modal title="Command palette" onClose={close}>
    <div className="form-body palette"><label className="inline-search"><Search size={18}/><input autoFocus aria-label="Command or search term" placeholder="Type a command or search…" value={query}
      onChange={event=>{setQuery(event.target.value);setPosition(0);}} onKeyDown={event=>{
        if(event.key==='ArrowDown'){event.preventDefault();setPosition(Math.min(options.length-1,position+1));}
        if(event.key==='ArrowUp'){event.preventDefault();setPosition(Math.max(0,position-1));}
        if(event.key==='Enter'){event.preventDefault();execute(position);}
      }}/></label>
      <ul>{options.map((option,index)=><li key={option.key}><button type="button" className={index===position?'current':''} onMouseEnter={()=>setPosition(index)} onClick={()=>execute(index)}>
        <span>{option.title}</span><small>{option.type}</small><ArrowRight size={15}/></button></li>)}</ul>
      {!options.length&&<Empty>No matching commands or records.</Empty>}
    </div>
  </Modal>;
}
createRoot(document.getElementById('root')!).render(<App/>);
