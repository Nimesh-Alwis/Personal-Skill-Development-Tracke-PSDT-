import { useState } from 'react';
import { call } from '../data';
import { Button, Field, Modal } from '../ui';
import { arrange, bounds, connector, members, percent, typeLabel,
  type Box, type CanvasState, type Graph, type Node, type RoadmapDocument } from './model';
import { emptyDocument, message } from './RoadmapImport';

const keys=['title','description','start_date','due_date','due_time','scheduled_date','status','priority','estimate_minutes',
  'actual_minutes','actual_on','completed_on','notes','tags','resources','recurring','recurrence_rule','repeat_until','repeat_from',
  'daily_priority','icon','color','technologies','github','checklist','files','progress'] as const;
const privateKeys=['notes','resources','files','github'] as const;
export function exportDocument(graph:Graph,nodes:Node[],state:CanvasState|undefined,includePrivate=false):RoadmapDocument{
  const ids=new Set(nodes.map(n=>n.id));
  const root=graph.nodes.find(n=>n.id==='root');
  const sorted=nodes.some(n=>n.id==='root')?nodes:root?[root,...nodes]:nodes;
  return {...emptyDocument('Roadmap'),nodes:sorted.map(n=>{
    const row=Object.fromEntries(keys.filter(k=>includePrivate||!(privateKeys as readonly string[]).includes(k))
      .filter(k=>k in n.record).map(k=>[k,n.record[k as keyof typeof n.record]]));
    return {...row,...(n.record.roadmap_blocked?{status:'Blocked'}:{}),id:n.id,type:n.type,
      parent:n.parent&&ids.has(n.parent)?n.parent:n.id==='root'?null:'root',title:n.record.title};
  }),dependencies:graph.dependencies.filter(e=>ids.has(e.source)&&ids.has(e.target)),
    canvas:state&&{...state,positions:Object.fromEntries(Object.entries(state.positions).map(([mode,positions])=>
      [mode,Object.fromEntries(Object.entries(positions).filter(([id])=>ids.has(id)))])),
    styles:Object.fromEntries(Object.entries(state.styles).filter(([id])=>ids.has(id))),
    collapsed:state.collapsed.filter(id=>ids.has(id)),hidden:state.hidden.filter(id=>ids.has(id)),
    relations:state.relations.filter(e=>ids.has(e.source)&&ids.has(e.target))}};
}
function markdown(document:RoadmapDocument){
  const children=new Map<string|null,typeof document.nodes>();
  for(const node of document.nodes){const items=children.get(node.parent)??[];items.push(node);children.set(node.parent,items);}
  const lines:string[]=[];
  const clean=(value:string)=>value.replace(/[\r\n]+/g,' ').replace(/[<>]/g,char=>char==='<'?'&lt;':'&gt;');
  function visit(node:RoadmapDocument['nodes'][number],depth:number,taskDepth:number){
    const title=clean(node.title);
    const bullet=node.type==='task';
    const prefix=bullet?'  '.repeat(taskDepth)+'- ['+(node.status==='Completed'?'x':' ')+'] ':'#'.repeat(node.type==='project'?1:2)+' ';
    const extras=[node.description&&'description: '+clean(node.description),node.due_date&&'due: '+node.due_date,
      node.priority&&'priority: '+node.priority,node.estimate_minutes&&'estimate: '+node.estimate_minutes,
      node.notes&&'notes: '+clean(node.notes)].filter(Boolean);
    lines.push(prefix+title+(bullet&&extras.length?' | '+extras.join(' | '):''));
    if(!bullet&&(node.description||node.notes)){
      if(node.description)lines.push('',clean(node.description));
      if(node.notes)lines.push('',clean(node.notes));
    }
    if(!bullet)lines.push('');
    for(const child of children.get(node.id)??[])visit(child,depth+1,bullet?taskDepth+1:0);
  }
  for(const root of children.get(null)??[])visit(root,0,0);
  return lines.join('\n')+'\n';
}
const xml=(value:string)=>value.replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[char]!));
function diagram(nodes:Node[],boxes:Record<string,Box>,state:CanvasState,graph:Graph,background:string){
  const area=bounds(Object.values(boxes));
  const width=Math.ceil(area.width)+64,height=Math.ceil(area.height)+64;
  const color=(node:Node)=>state.styles[node.id]?.color??(node.type==='project'?'#7c3aed':node.type==='phase'?'#8b5cf6':'#5073d7');
  const dark=background!=='#ffffff';
  const body=nodes.map(node=>{
    const b=boxes[node.id];
    if(!b)return '';
    const {width:w,height:h}=b,{x,y}=b;
    const shape=state.styles[node.id]?.shape??'rounded';
    const outline=shape==='diamond'?'<polygon points="'+(x+w/2)+','+y+' '+(x+w)+','+(y+h/2)+' '+(x+w/2)+','+(y+h)+' '+x+','+(y+h/2)+'"':
      shape==='circle'?'<ellipse cx="'+(x+w/2)+'" cy="'+(y+h/2)+'" rx="'+w/2+'" ry="'+h/2+'"':
      '<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="'+(shape==='pill'?h/2:shape==='rounded'?15:shape==='note'?5:0)+'"';
    const shift=shape==='diamond'||shape==='pill'||shape==='circle'?w*.22:14;
    const label=Array.from(node.record.title).slice(0,Math.max(8,Math.floor((w-shift*2)/7))).join('');
    return outline+' fill="'+(dark?'#231936':'#f5f0fb')+'" stroke="'+color(node)+'" stroke-width="2"/>'+
      '<text x="'+(x+shift)+'" y="'+(y+26)+'" fill="'+(dark?'#c7b6e9':'#5b368c')+'" font-size="11">'+xml(typeLabel(node))+'</text>'+
      '<text x="'+(x+shift)+'" y="'+(y+h/2+4)+'" fill="'+(dark?'#f5f3ff':'#221635')+'" font-size="15" font-weight="bold">'+xml(label)+'</text>'+
      (h>=96?'<text x="'+(x+shift)+'" y="'+(y+h-16)+'" fill="'+(dark?'#c7b6e9':'#5b368c')+'" font-size="11">'+
        xml((node.type==='task'?node.blocked?'Blocked':node.record.status:percent(node)+'% complete')+
          (node.record.due_date?' · '+node.record.due_date:''))+'</text>':'');
  }).join('');
  const edges=[...nodes.filter(n=>n.parent).map(n=>({source:n.parent!,target:n.id,type:'hierarchy'})),
    ...graph.dependencies.map(e=>({...e,type:'dependency'})),...state.relations.map(e=>({...e,type:'relationship'}))];
  const lines=edges.map(e=>{
    if(!boxes[e.source]||!boxes[e.target])return '';
    const tint=e.type==='dependency'?'#8b5cf6':dark?'#ad9bbc':'#776485';
    return '<path d="'+connector(boxes[e.source],boxes[e.target],state.preferences.arrow==='straight')+
      '" fill="none" stroke="'+tint+'" stroke-width="2"'+(e.type==='relationship'?' stroke-dasharray="3 5"':'')+
      (e.type==='dependency'||state.preferences.layout==='flow'?' marker-end="url(#arrow)"':'')+'/>';
  }).join('');
  const backdrop=background==='transparent'?'':'<rect width="100%" height="100%" fill="'+background+'"/>';
  return {width,height,svg:'<svg xmlns="http://www.w3.org/2000/svg" width="'+width+'" height="'+height+'" viewBox="0 0 '+width+' '+height+'">'+
    '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path fill="#8b5cf6" d="M0 0L10 5L0 10z"/></marker></defs>'+
    backdrop+'<g font-family="Segoe UI, sans-serif" transform="translate('+(32-area.x)+' '+(32-area.y)+')">'+lines+body+'</g></svg>'};
}
async function raster(picture:ReturnType<typeof diagram>,scale:number){
  const width=Math.ceil(picture.width*scale),height=Math.ceil(picture.height*scale);
  if(width*height>32_000_000||width>16384||height>16384)throw new Error('This image is too large. Use a smaller scope, a lower scale, or SVG.');
  const img=new Image();
  await new Promise<void>((resolve,reject)=>{
    img.onload=()=>resolve();img.onerror=()=>reject(new Error('The diagram could not be rendered.'));
    img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(picture.svg);
  });
  const canvas=document.createElement('canvas');canvas.width=width;canvas.height=height;
  const ctx=canvas.getContext('2d');if(!ctx)throw new Error('Image export is unavailable in this window.');
  ctx.drawImage(img,0,0,width,height);
  const blob=await new Promise<Blob>((resolve,reject)=>canvas.toBlob(value=>value?resolve(value):reject(new Error('The PNG could not be generated.'))));
  return await new Promise<string>((resolve,reject)=>{
    const reader=new FileReader();reader.onerror=()=>reject(reader.error);
    reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.readAsDataURL(blob);
  });
}
export default function RoadmapExport({graph,state,visible,boxes,selection,close,done}:{graph:Graph;state:CanvasState;visible:Node[];
  boxes:Record<string,Box>;selection:string[];close:()=>void;done:(message:string)=>void}){
  const [extension,setExtension]=useState('png');
  const [scope,setScope]=useState('visible');
  const [notes,setNotes]=useState(false);
  const [layout,setLayout]=useState(true);
  const [background,setBackground]=useState('#181123');
  const [scale,setScale]=useState(2);
  const [page,setPage]=useState({size:'A4',orientation:'landscape',margin:32,paginate:false});
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const image=['png','svg','pdf'].includes(extension);
  async function save(){
    try{
      setBusy(true);setError('');
      const branch=selection[0]?members(graph.nodes,selection[0]):new Set<string>();
      const included=scope==='all'?graph.nodes:scope==='visible'?visible:
        graph.nodes.filter(n=>scope==='branch'?branch.has(n.id):selection.includes(n.id));
      if(!included.length)throw new Error('Select nodes to export.');
      const doc=exportDocument(graph,included,layout?state:undefined,notes);
      let content:string;
      if(extension==='json')content=JSON.stringify(doc,null,2);
      else if(extension==='md')content=markdown(doc);
      else{
        const all=scope==='visible'?boxes:arrange(graph.nodes,state,graph.dependencies);
        const filtered=Object.fromEntries(included.map(n=>[n.id,all[n.id]]).filter(([,box])=>box));
        const picture=diagram(included,filtered,state,graph,background);
        content=extension==='svg'?picture.svg:await raster(picture,scale);
      }
      const result=await call<{name:string}|null>('file',{action:'roadmap_export',extension,content,page});
      if(result){done('Saved '+result.name);close();}
    }catch(reason){setError(message(reason));}finally{setBusy(false);}
  }
  return <Modal title="Export roadmap" onClose={close}><div className="form-body">
    <div className="rm-form-pair"><Field label="Format"><select value={extension} onChange={e=>setExtension(e.target.value)}>
      {['png','svg','pdf','md','json'].map(value=><option value={value} key={value}>{value==='md'?'Markdown':value.toUpperCase()}</option>)}</select></Field>
    <Field label="Scope"><select value={scope} onChange={e=>setScope(e.target.value)}><option value="visible">Visible canvas</option><option value="all">Entire roadmap</option>
      <option value="branch" disabled={!selection.length}>Selected branch or phase</option><option value="selection" disabled={!selection.length}>Selected nodes</option></select></Field></div>
    {image&&<div className="rm-form-pair"><Field label="Background"><select value={background} onChange={e=>setBackground(e.target.value)}>
      <option value="#181123">Dark</option><option value="#ffffff">Light</option><option value="transparent">Transparent</option></select></Field>
    {extension!=='svg'&&<Field label="Scale"><select value={scale} onChange={e=>setScale(+e.target.value)}>{[.5,1,2,3,4].map(n=><option key={n} value={n}>{n}×</option>)}</select></Field>}</div>}
    {extension==='pdf'&&<><div className="rm-form-pair"><Field label="Paper size"><select value={page.size} onChange={e=>setPage({...page,size:e.target.value})}>
      {['A4','Letter','A3'].map(item=><option key={item}>{item}</option>)}</select></Field>
      <Field label="Orientation"><select value={page.orientation} onChange={e=>setPage({...page,orientation:e.target.value})}>
        <option value="landscape">Landscape</option><option value="portrait">Portrait</option></select></Field></div>
      <Field label="Margins (px)"><input type="number" min="0" max="160" value={page.margin} onChange={e=>setPage({...page,margin:+e.target.value})}/></Field>
      <label className="check-label"><input type="checkbox" checked={page.paginate} onChange={e=>setPage({...page,paginate:e.target.checked})}/> Paginate at the selected scale</label></>}
    {!image&&<label className="check-label"><input type="checkbox" checked={notes} onChange={e=>setNotes(e.target.checked)}/> Include private notes and links</label>}
    {notes&&!image&&<p className="muted">The exported file can be read by anyone who receives it.</p>}
    {extension==='json'&&<label className="check-label"><input type="checkbox" checked={layout} onChange={e=>setLayout(e.target.checked)}/> Include canvas settings</label>}
    {error&&<p className="rm-error" role="alert">{error}</p>}
  </div><footer><Button onClick={close}>Cancel</Button><Button className="primary" disabled={busy} onClick={()=>void save()}>{busy?'Preparing…':'Save export'}</Button></footer></Modal>;
}
