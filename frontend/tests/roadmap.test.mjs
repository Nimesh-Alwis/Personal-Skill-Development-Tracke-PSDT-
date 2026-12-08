import assert from 'node:assert/strict';
import test from 'node:test';
import { performance } from 'node:perf_hooks';
import { arrange, bounds, connector, fit, initialState, overlap, showing } from '../src/roadmap/model.ts';

function roadmap(phases, tasks, subtasks){
  const nodes=[{id:'root',parent:null,type:'project',depth:0}];
  let next=1;
  for (let phase=0;phase<phases;phase++){
    const key='p'+next++;
    nodes.push({id:key,parent:'root',type:'phase',depth:1});
    for(let task=0;task<tasks;task++){
      const main='t'+next++;
      nodes.push({id:main,parent:key,type:'task',depth:2});
      for(let sub=0;sub<subtasks;sub++)nodes.push({id:'t'+next++,parent:main,type:'task',depth:3});
    }
  }
  return nodes;
}
const graph=(nodes,state={})=>({nodes,state});
test('opening a new canvas collapses phases and reopening preserves preferences',()=>{
  const nodes=roadmap(4,3,2);
  const state=initialState(graph(nodes));
  assert.equal(showing(nodes,state,null,null).length,5);
  assert.equal(showing(nodes,{...state,collapsed:[]},null,null).length,nodes.length);
  const list=showing(nodes,state,'p1',null);
  assert.equal(list.length,10);
  assert.equal(list[0].id,'p1');
  const restored=initialState(graph(nodes,{collapsed:['root'],preferences:{layout:'mind'},viewport:{zoom:.6}}));
  assert.deepEqual(showing(nodes,restored,null,null).map(n=>n.id),['root']);
  assert.equal(restored.preferences.layout,'mind');
  assert.equal(restored.viewport.zoom,.6);
});
test('all layouts fit mixed-size nodes without overlaps and keep independent saved positions',()=>{
  const nodes=roadmap(6,4,2);
  const state=initialState(graph(nodes,{collapsed:[],styles:{p1:{width:340,height:187},t2:{height:80}}}));
  for(const layout of ['tree','horizontal','mind','flow']){
    state.preferences.layout=layout;
    const boxes=arrange(nodes,state,[{source:'t2',target:'t5',kind:'FS'}]);
    const list=Object.values(boxes);
    assert.equal(list.length,nodes.length);
    for(const [index,a] of list.entries())for(const b of list.slice(index+1))assert.equal(overlap(a,b),false,layout);
    assert.ok(Number.isFinite(fit(bounds(list),900,700).zoom));
    if(layout==='flow')assert.ok(boxes.t5.x>boxes.t2.x);
    assert.match(connector(boxes.root,boxes.p1),/^M .* C /);
  }
  state.positions={tree:{root:{x:-732,y:658}},mind:{root:{x:120,y:20}}};
  state.styles.root={locked:true};
  state.preferences.layout='tree';
  assert.equal(arrange(nodes,state,[],true).root.x,-732);
  state.preferences.layout='mind';
  assert.equal(arrange(nodes,state,[],true).root.x,120);
});
test('layout timings for small, medium, and large expanded roadmaps',()=>{
  for(const [phase,task,sub] of [[3,4,2],[12,7,3],[24,12,5]]){
    const nodes=roadmap(phase,task,sub);
    const state=initialState(graph(nodes,{collapsed:[]}));
    const timings=[];
    for(const layout of ['tree','horizontal','mind','flow']){
      state.preferences.layout=layout;
      arrange(nodes,state,[]);
      const start=performance.now();
      for(let i=0;i<12;i++)assert.equal(Object.keys(arrange(nodes,state,[])).length,nodes.length);
      timings.push(layout+' '+((performance.now()-start)/12).toFixed(2)+' ms');
    }
    console.log(nodes.length+' nodes — '+timings.join(', '));
  }
});
