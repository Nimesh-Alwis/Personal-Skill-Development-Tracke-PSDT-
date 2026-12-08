import { useCallback, useEffect, useRef, useState } from 'react';
import { call } from '../data';
import { initialState, type CanvasState, type Graph } from './model';
import { message } from './RoadmapImport';

type Status='All changes saved'|'Unsaved changes'|'Saving…'|'Save failed';
export function useRoadmapState(graph:Graph,notify:(message:string)=>void){
  const [state,setState]=useState(()=>initialState(graph));
  const [status,setStatus]=useState<Status>('All changes saved');
  const ref=useRef(state);
  const revision=useRef(graph.revision);
  const saved=useRef(state);
  const timeout=useRef(0);
  const inFlight=useRef<Promise<boolean>|null>(null);
  const mounted=useRef(false);
  const id=graph.roadmap.id;
  const flush=useCallback(async function save():Promise<boolean>{
    window.clearTimeout(timeout.current);
    if(inFlight.current){
      if(!await inFlight.current)return false;
      return save();
    }
    if(saved.current===ref.current)return true;
    const data=ref.current;
    if(mounted.current)setStatus('Saving…');
    const job=call<number>('roadmap_canvas',{identifier:id,state:data,revision:revision.current}).then(value=>{
      revision.current=value;saved.current=data;
      if(mounted.current)setStatus(data===ref.current?'All changes saved':'Unsaved changes');
      return true;
    }).catch(reason=>{
      if(mounted.current)setStatus('Save failed');
      notify(message(reason));
      return false;
    });
    inFlight.current=job;
    const ok=await job;
    inFlight.current=null;
    if(ok&&saved.current!==ref.current)return save();
    return ok;
  },[id,notify]);
  const update=useCallback((next:CanvasState)=>{
    if(ref.current===next)return;
    ref.current=next;
    setState(next);
    setStatus('Unsaved changes');
    window.clearTimeout(timeout.current);
    timeout.current=window.setTimeout(()=>void flush(),320);
  },[flush]);
  useEffect(()=>{
    mounted.current=true;
    function visibility(){if(document.hidden)void flush();}
    function leave(){void flush();}
    document.addEventListener('visibilitychange',visibility);
    window.addEventListener('pagehide',leave);
    return ()=>{
      mounted.current=false;
      document.removeEventListener('visibilitychange',visibility);
      window.removeEventListener('pagehide',leave);
      void flush();
    };
  },[flush]);
  return {state,status,update,ref,flush};
}
