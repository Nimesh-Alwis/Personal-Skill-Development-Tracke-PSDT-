import { copyright, fullName, productName, publisher, version } from './branding';
import { useState } from 'react';
import { Archive, Bell, Download, Monitor, Moon, Palette, Save, Sun, Upload } from 'lucide-react';
import { call, dayLabel, minutes, type Workspace } from './data';
import { Choices, idOf, read, type Mutate } from './Editors';
import { Confirm } from './Pages';
import { Button, Empty, Field, Heading, Modal, TaskLine } from './ui';
import type { Task } from './data';

const colors={background:'#111110',sidebar:'#171614',card:'#1d1b19',field:'#23201d',border:'#36302b',text:'#f4eee3',muted:'#a69d91',accent:'#ff7139'};
export function SettingsPage({data,mutate}:{data:Workspace;mutate:Mutate}) {
  const settings=data.settings;
  const [restore,setRestore]=useState<{summary:string;token:string}|null>(null);
  const [about,setAbout]=useState(false);
  let customization:Record<string,Record<string,string>>={};
  try{customization=JSON.parse(settings.custom_palette||'{}');}catch{}
  const activeTheme=settings.theme==='Light'?'Light':'Dark';
  const selected=customization[activeTheme]||{};
  return <><Heading title="Settings" action={<Button onClick={()=>setAbout(true)}>About {productName}</Button>}/>
    <div className="settings-grid">
      <section className="surface settings-panel"><h2><Palette size={20}/> Appearance</h2>
        <div className="row-actions">{[['Dark',Moon],['Light',Sun]].map(([theme,Icon])=>{
          const Symbol=Icon as typeof Moon;const name=theme as string;
          return <Button key={name} className={activeTheme===name?'is-active':''} aria-pressed={activeTheme===name} onClick={()=>void mutate('settings',{values:{theme:name}},'Theme saved')}><Symbol size={16}/> {name}</Button>;
        })}</div>
        <label className="check-label"><input type="checkbox" checked={settings.react_reduced_motion==='1'} onChange={event=>void mutate('settings',{values:{react_reduced_motion:event.target.checked?'1':'0'}})}/> Reduce motion</label>
        <form key={`palette-${activeTheme}-${settings.custom_palette}`} onSubmit={async event=>{
          const values=read(event);
          await mutate('settings',{values:{custom_palette:JSON.stringify({...customization,[activeTheme]:values})}},'Custom colors saved');
        }}><div className="palette-fields">{Object.entries(colors).map(([key,value])=><Field key={key} label={key}>
          <input type="color" name={key} defaultValue={selected[key]||value}/>
        </Field>)}</div><div className="row-actions"><Button type="submit"><Save size={15}/> Save custom colors</Button>
          {Object.keys(selected).length>0&&<Button onClick={()=>{const all={...customization};delete all[activeTheme];void mutate('settings',{values:{custom_palette:JSON.stringify(all)}},'Default colors restored');}}>Reset colors</Button>}</div></form>
      </section>
      <section className="surface settings-panel"><h2><Monitor size={20}/> Workspace</h2>
        <form onSubmit={async event=>{const values=read(event);await mutate('settings',{values},'Workspace preferences saved');}}>
          <Field label="Workspace name"><input name="display_name" placeholder={productName} defaultValue={settings.display_name}/></Field>
          <Field label="Time zone"><input name="timezone" defaultValue={settings.timezone} required/></Field>
          <Field label="Font size"><input name="font_size" type="number" min="11" max="22" defaultValue={settings.font_size}/></Field>
          <Field label="Default priority"><select name="default_priority" defaultValue={settings.default_priority}>{['Critical','High','Medium','Low'].map(priority=><option key={priority}>{priority}</option>)}</select></Field>
          <Button className="primary" type="submit">Save workspace</Button>
        </form>
      </section>
      <section className="surface settings-panel"><h2><Bell size={20}/> Notifications</h2>
        <form onSubmit={async event=>{const settings=read(event);await mutate('settings',{values:{...settings,desktop_reminders:settings.desktop_reminders?'1':'0'}},'Notifications saved');}}>
          <label className="check-label"><input type="checkbox" name="desktop_reminders" defaultChecked={settings.desktop_reminders==='1'}/> Enable reminders</label>
          <div className="form-grid"><Field label="Quiet hours start"><input type="time" name="quiet_start" defaultValue={settings.quiet_start}/></Field>
            <Field label="Quiet hours end"><input type="time" name="quiet_end" defaultValue={settings.quiet_end}/></Field></div>
          <Button type="submit">Save notifications</Button>
        </form>
      </section>
      <section className="surface settings-panel"><h2><Monitor size={20}/> Windows integration</h2>
        <form onSubmit={async event=>{
          const values=read(event);
          const flags=['tray','minimize_to_tray','track_in_tray','start_with_windows'];
          await mutate('settings',{values:Object.fromEntries(flags.map(key=>[key,values[key]?'1':'0']))},'Windows preferences saved');
        }}>
          {([['tray','Keep Toodle running in the system tray after closing the window'],
            ['minimize_to_tray','Hide minimized windows in the tray'],
            ['track_in_tray','Keep the timer running in the tray'],
            ['start_with_windows','Launch Toodle when I sign in']] as const).map(([key,label])=>
            <label className="check-label" key={key}><input type="checkbox" name={key} defaultChecked={settings[key]==='1'}/>{label}</label>
          )}
          <Button type="submit">Save Windows preferences</Button>
        </form>
      </section>
      <section className="surface settings-panel"><h2><Archive size={20}/> Data & backups</h2>
        <div className="row-actions">
          <Button onClick={()=>void mutate('file',{action:'backup'})}><Download size={16}/> SQLite backup</Button>
          <Button onClick={()=>void mutate('file',{action:'workspace_export'})}><Download size={16}/> Workspace JSON</Button>
          <Button onClick={()=>void mutate('file',{action:'tasks_export'})}><Download size={16}/> Tasks CSV</Button>
          <Button onClick={()=>void mutate('file',{action:'progress_export'})}><Download size={16}/> Progress report</Button>
          {(['backup_preview','workspace_preview'] as const).map(action=><Button key={action} onClick={async()=>{const selection=await mutate<{summary:string;token:string}|null>('file',{action});if(selection)setRestore(selection);}}><Upload size={16}/> {action==='backup_preview'?'Restore SQLite':'Import workspace'}</Button>)}
        </div>
      </section>
    </div>
    {about&&<Modal title={`About ${productName}`} onClose={()=>setAbout(false)}><div className="form-body">
      <h3>{fullName}</h3><p>Version {version}</p><p>Personal Productivity &amp; Task Management Application</p>
      <p>Published and developed by {publisher}</p><p>{copyright}</p>
    </div></Modal>}
    {restore&&<Confirm title="Restore workspace?" onClose={()=>setRestore(null)} action={async()=>{await mutate('restore',{token:restore.token},'Workspace restored');setRestore(null);}}>
      <p className="whitespace-pre-wrap">{restore.summary}</p><p>A safety backup will be created before restoring.</p>
    </Confirm>}
  </>;
}
export function CapacityEditor({data,mutate,onClose}:{data:Workspace;mutate:Mutate;onClose:()=>void}) {
  return <Modal title="Work capacity" onClose={onClose}>
    <form onSubmit={async event=>{const values=read(event);await mutate('work_targets',{day:data.today,minutes:values.minutes===''?null:Number(values.minutes)},'Today’s target updated');onClose();}}>
      <div className="form-body"><Field label="Today’s target in minutes (blank uses the weekday target)"><input type="number" name="minutes" min="0" max="1440" defaultValue={data.target}/></Field>
        <Button type="submit" className="primary">Save today’s target</Button></div>
    </form>
    <form onSubmit={async event=>{const values=read(event);await mutate('work_targets',{week:Array.from({length:7},(_,index)=>Number(values[String(index)]))},'Weekly targets saved');onClose();}}>
      <div className="form-body form-grid">{['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'].map((name,index)=><Field key={name} label={name}><input type="number" min="0" max="1440" name={String(index)} defaultValue={data.dayTargets[index]}/></Field>)}</div>
      <footer><Button onClick={onClose}>Cancel</Button><Button type="submit">Save weekly targets</Button></footer>
    </form>
  </Modal>;
}
export function ReviewPage({data,mutate}:{data:Workspace;mutate:Mutate}) {
  const [reflection,setReflection]=useState(data.settings.react_today_reflection||'');
  return <><Heading title="Daily Review" sub={dayLabel(data.today,{weekday:'long',month:'long',day:'numeric'})}/>
    <div className="summary-grid">{[['Productive work',minutes(data.worked/60)],['Time on breaks',minutes(data.breaks/60)],['Due today',String(data.counts['Due today'])]].map(([name,value])=><section className="surface stat" key={name}><h2>{name}</h2><strong>{value}</strong></section>)}</div>
    <section className="surface settings-panel"><h2>Reflection</h2><form onSubmit={async event=>{event.preventDefault();await mutate('review',{reflection},'Reflection saved');}}>
      <Field label="Notes from today"><textarea value={reflection} onChange={e=>setReflection(e.target.value)}/></Field><Button type="submit" className="primary">Save reflection</Button>
    </form></section></>;
}
export function HabitsPage({data,toggle,open}:{data:Workspace;toggle:(task:Task)=>void;open:(task:Task)=>void}) {
  return <><Heading title="Habits"/><section className="surface work-list">
    {data.todayTasks.filter(task=>!!task.occurrence).map(task=><TaskLine key={`${task.id}:${task.occurrence}`} task={task} onToggle={()=>toggle(task)} onOpen={()=>open(task)}/>)}
    {!data.todayTasks.some(task=>!!task.occurrence)&&<Empty>No recurring tasks today.</Empty>}
  </section></>;
}
