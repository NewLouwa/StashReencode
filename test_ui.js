const React=require('react'), {create,act}=require('react-test-renderer'), assert=require('node:assert/strict');
let Page,task;
global.window={PluginApi:{React,libraries:{},register:{route:(p,c)=>Page=c},patch:{before(){}}}};
Object.defineProperty(global,'localStorage',{value:{}});
global.fetch=async (_,req)=>{
  const {query,variables}=JSON.parse(req.body);
  const data=query.includes('findScenes')?{findScenes:{count:1,scenes:[{id:'7',tags:[],files:[{id:'12',size:123456,duration:5,width:640,height:360,video_codec:'h264'}]}]}}:
    query.includes('runPluginTask')?{runPluginTask:(task=variables.a,1)}:
    {runPluginOperation:{state:'done',results:[{scene:'7',file:'test.mkv',size:5000,ssim:0.98}]}};
  return {json:async()=>({data})};
};
require('./reencode');
(async()=>{
  const ui=create(React.createElement(Page));
  const click=label=>act(async()=>{await ui.root.findAllByType('button').find(b=>b.children[0]===label).props.onClick()});
  await click('Analyze library');
  await click('Français');
  await click('Les 20 premiers');
  await click('Comparer 10 s');
  assert.equal(task.strategy,'manual');
  assert.equal(task.minimum,'');
  assert.equal(task.mode,'sample');
  assert.deepEqual(JSON.parse(task.selection),[['7','12',123456]]);
  assert.match(ui.root.findByType('summary').children[0],/0.98/);
  ui.unmount();
  console.log('UI OK');
})();
