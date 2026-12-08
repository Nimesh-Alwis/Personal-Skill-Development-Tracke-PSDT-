export type Deadline = { text: string; color: string; state: string; days: number | null };
export type Task = {
  id: number; title: string; description: string; occurrence: string; status: string;
  priority: string; due_date: string; due_time: string; start_date: string; scheduled_date: string;
  estimate_minutes: number; actual_minutes: number; completed_on: string; notes: string; resources: string;
  tags: string; recurring: number; recurrence_rule: string; repeat_until: string; archived: number; blocked?: number; roadmap_blocked?:number;
  project_id: number | null; effective_project_id: number | null; phase_id: number | null;
  category_id: number | null; parent_id: number | null; roadmap_id: number | null;
  category: string | null; project: string | null; phase: string | null; deadline: Deadline;
};
export type Item = { id: number; title: string; description?: string; color?: string };
export type Project = Item & {
  status: string; progress: number; due_date: string; start_date: string; is_muted: number; archived: number;
  category_id: number | null; notes: string; github: string; technologies: string; priority: string;
  estimate_minutes: number; tags: string; resources: string; icon: string; checklist: string; files: string;
};
export type Journal = Item & {
  day: string; minutes: number; understood: string; exercises: string; problems: string; solutions: string;
  commands: string; resources: string; tomorrow: string; notes: string; project_id: number | null; task_id: number | null;
};
export type TimeEntry = {
  id: number; day: string; seconds: number; category: string; project: string | null; task: string | null;
  kind: string; project_id: number | null; task_id: number | null; note: string; started_at: string;
};
export type Timer = { state: 'idle' | 'running' | 'paused'; elapsed: number; limit: number; kind: string;
  task: string; task_id: number | null; recoverable: number | null };
export type Day = { day: string; seconds: number; target: number };
export type Workspace = {
  today: string; settings: Record<string, string>; totals: Record<string, number>; counts: Record<string, number>;
  worked: number; tracked: number; breaks: number; target: number; weekTarget: number; weekly: Day[]; dayTargets: number[];
  todayTasks: Task[]; upcoming: Task[]; recent: Task[]; tasks: Task[];
  projects: Project[]; categories: Item[]; roadmaps: import('./roadmap/model').Roadmap[]; phases: (Item & {roadmap_id: number | null; project_id: number | null})[];
  journal: Journal[]; entries: TimeEntry[]; byCategory: Record<string, number>; timer: Timer;
  analytics: { breakdown: Record<string, Record<string, Record<string, number>>>;
    onTime: [number, number]; repeats: [number, number]; completedByDay: Record<string, number>; estimated: number };
};
export type Block={id:number; title:string; day:string; clock:string; minutes:number; task_id:number|null};
export type CalendarData={days:Record<string,Task[]>; blocks:Block[]};
export type Preview={document:unknown; counts:Record<string,number>; warnings:string[]};
export type Notice={id:number; title:string; fire_at:string; state:string};
type Reply<T> = {data:T} | {error:string};
declare global { interface Window { pywebview?: { api: { call: (name:string, args:object) => Promise<Reply<unknown>> } } } }

export function ready() {
  if (typeof window.pywebview?.api?.call === 'function') return Promise.resolve();
  return new Promise<void>((resolve, reject) => {
    const timeout = window.setTimeout(() => reject(new Error('Open Toodle from its desktop launcher.')), 12000);
    window.addEventListener('pywebviewready', () => {window.clearTimeout(timeout); resolve();}, {once:true});
  });
}
export async function call<T = void>(name: string, args: object = {}): Promise<T> {
  const bridge = window.pywebview?.api;
  if (typeof bridge?.call !== 'function') throw new Error('The desktop connection is still starting.');
  const result = await bridge.call(name, args);
  if ('error' in result) throw new Error(result.error);
  return result.data as T;
}
export const taskKey = (task: Task) => task.occurrence ? `${task.id}:${task.occurrence}` : String(task.id);
export const minutes = (value:number) => {
  const number = Math.max(0, Math.floor(value));
  return `${Math.floor(number/60)}h ${String(number%60).padStart(2,'0')}m`;
};
export const clock = (seconds:number) => `${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}`;
export const toDate = (day:string) => new Date(`${day}T12:00:00`);
export const dayLabel = (day:string, options: Intl.DateTimeFormatOptions = {month:'short', day:'numeric'}) =>
  day ? new Intl.DateTimeFormat('en',options).format(toDate(day)) : 'No deadline';
export function dateKey(day:Date) {
  return `${day.getFullYear()}-${String(day.getMonth()+1).padStart(2,'0')}-${String(day.getDate()).padStart(2,'0')}`;
}
export function addDays(day:string, amount:number) {
  const date = toDate(day); date.setDate(date.getDate()+amount); return dateKey(date);
}
export function monthCells(month:string) {
  const first = month.slice(0,7)+'-01';
  const start=addDays(first,-((toDate(first).getDay()+6)%7));
  return Array.from({length:42},(_,index)=>addDays(start,index));
}
export const priorities=['Critical','High','Medium','Low'];
export const statuses=['Not Started','In Progress','On Hold','Completed'];
export const taskStatuses=[...statuses.slice(0,2),'Blocked',...statuses.slice(2)];
