import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from 'react';
import { Check, ChevronRight, Circle, X } from 'lucide-react';
import { motion } from 'motion/react';
import { dayLabel, type Task } from './data';

export function Button({children, className='', ...props}:ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" className={`button ${className}`} {...props}>{children}</button>;
}
export function Progress({value, label='Progress'}:{value:number;label?:string}) {
  const progress=Math.max(0,Math.min(100,value));
  return <div className="track" role="progressbar" aria-label={label} aria-valuenow={Math.round(progress)} aria-valuemin={0} aria-valuemax={100}>
    <motion.span initial={{width:0}} animate={{width:`${progress}%`}} transition={{duration:.48}} />
  </div>;
}
export function Heading({title, sub, action}:{title:string;sub?:string;action?:ReactNode}) {
  return <header className="page-heading"><div>{sub&&<p>{sub}</p>}<h1>{title}</h1></div>{action}</header>;
}
export function Empty({children}:{children:ReactNode}) {
  return <p className="empty">{children}</p>;
}
export function Field({label,children}:{label:string;children:ReactNode}) {
  return <label className="field"><span>{label}</span>{children}</label>;
}
export function Deadline({task}:{task:Task}) {
  const state=task.deadline.state;
  return <span className={`deadline deadline--${state}`} title={task.deadline.text}>
    {state==='completed' ? 'Done' : state==='none' ? 'No deadline' : task.deadline.text}
  </span>;
}
export function TaskLine({task,onOpen,onToggle}:{task:Task;onOpen:()=>void;onToggle:()=>void}) {
  const done=task.status==='Completed';
  return <div className={`task-line ${done?'task-line--done':''}`}>
    <Button className="check-action" aria-label={(done?'Reopen ':'Complete ')+task.title} onClick={onToggle}>
      {done?<Check size={17}/>:<Circle size={17}/>}
    </Button>
    <button type="button" className="task-title" onClick={onOpen}><strong>{task.title}</strong>
      {(task.project||task.blocked)&&<span>{[task.project,task.blocked?'Blocked':''].filter(Boolean).join(' · ')}</span>}</button>
    <Deadline task={task}/><Button className="icon task-chevron" onClick={onOpen} aria-label={`Details for ${task.title}`}><ChevronRight size={15}/></Button>
  </div>;
}
export function Modal({title,children,onClose}:{title:string;children:ReactNode;onClose:()=>void}) {
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const dialog=ref.current;dialog?.showModal();return ()=>dialog?.close();},[]);
  return <dialog ref={ref} className="modal" onCancel={event=>{event.preventDefault();onClose();}} aria-label={title}>
    <header><h2>{title}</h2><Button className="icon" aria-label="Close dialog" onClick={onClose}><X size={20}/></Button></header>
    {children}
  </dialog>;
}
export function DateHeading({day}:{day:string}) {
  return <span>{dayLabel(day,{weekday:'long',month:'long',day:'numeric'})}</span>;
}
