const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
function load(file) {
    const context=vm.createContext({});
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../../quickshell/.config/quickshell/labfy-sway',file),'utf8')
        .replace(/^\.pragma library\s*\n/,''),context);
    return context;
}
const hide=load('dock/AutoHide.js');
let phase='hidden';
const input={suppressed:false,held:false,body:false,edge:false};
const event=(name='input') => phase=hide.next(phase,name,input);
assert.equal(event(),'hidden');
input.edge=true; assert.equal(event(),'arming');
input.edge=false; assert.equal(event(),'hidden');
input.edge=true; event(); assert.equal(event('deadline'),'shown');
input.edge=false; assert.equal(event(),'waiting');
input.body=true; assert.equal(event(),'shown');
input.body=false; event(); input.held=true; assert.equal(event(),'held');
assert.equal(event('deadline'),'held');
input.held=false; assert.equal(event(),'waiting');
assert.equal(event('deadline'),'hidden');
input.held=true; event(); input.suppressed=true; assert.equal(event(),'hidden');
assert.equal(hide.influence(0),1);
assert.ok(hide.influence(25)>hide.influence(55));
assert.equal(hide.influence(76),0);
assert.equal(hide.influence(-76),0);
assert.equal(hide.influence(-35),hide.influence(35));
for (let cursor=0; cursor<570; ++cursor) {
    const affected=Array.from({length:10},(_,i)=>i).filter(i=>hide.influence(i*57-cursor)>0);
    assert.ok(affected.length<=3);
    assert.ok(affected.length===0 || affected.at(-1)-affected[0]<=2);
}
const model=load('applications/WindowModel.js');
const apps=[{id:'kitty.desktop',aliases:['kitty'],iconSource:'file:///tela/kitty.svg'},
    {id:'org.app.desktop',aliases:['startup-class','executable']},
    {id:'org.other.desktop',aliases:['executable']}];
assert.equal(model.match(apps,{appId:'kitty'}).id,'kitty.desktop');
assert.equal(model.match(apps,{wmClass:'Startup-Class'}).id,'org.app.desktop');
assert.equal(model.match(apps,{appId:'executable'}),null);
assert.equal(model.match(apps,{title:'kitty'}),null);
let entries=model.entries(apps,['absent.desktop','kitty.desktop'],[{id:'10',appId:'kitty'},{id:'11',appId:'kitty'},
    {id:'12',appId:'unknown'}]);
assert.equal(entries[0].missing,true);
assert.equal(entries[1].windows.length,2);
assert.equal(entries[1].iconSource,apps[0].iconSource);
assert.equal(entries[2].pinned,false);
assert.equal(model.entries(apps,[],[]).length,0);
assert.equal(model.entries(apps,[],[{id:'11',appId:'kitty'}])[0].pinned,false);
assert.equal(model.entries(apps,['kitty.desktop'],[])[0].windows.length,0);
const dockModel=load('dock/DockModel.js');
const pins=[{id:'a.desktop',pinned:true},{id:'b.desktop',pinned:true},{id:'c.desktop',pinned:true}];
const live=[{id:'running.desktop',pinned:false}];
let laid=dockModel.entries(pins.concat(live),[{id:'sep-abcdefabcdef',position:1}]);
assert.equal(Array.from(laid, x=>x.id).join('|'),
  'a.desktop|sep-abcdefabcdef|b.desktop|c.desktop|dock-running-boundary|running.desktop');
assert.equal(laid[1].kind,'separator');
assert.equal(laid[4].kind,'automatic-separator');
assert.equal(dockModel.entries(pins,[]).length,3);
laid=dockModel.entries(pins,[{id:'sep-abcdefabcdef',position:9}]);
assert.equal(laid.at(-1).kind,'separator');
assert.equal(dockModel.hasSeparator([{position:1}],1),true);
assert.equal(dockModel.hasSeparator([],1),false);
assert.equal(dockModel.moveTarget(['a.desktop','b.desktop','c.desktop'],'b.desktop',-1).before,'a.desktop');
assert.equal(dockModel.moveTarget(['a.desktop','b.desktop','c.desktop'],'b.desktop',1).before,'');
assert.equal(dockModel.moveTarget(['a.desktop','b.desktop','c.desktop'],'a.desktop',-1),null);
assert.equal(dockModel.moveTarget(['a.desktop','b.desktop','c.desktop'],'c.desktop',1),null);
console.log('Dock state, separators and window models: PASS');

// Window-title storms must not mutate the identity model or invalidate clicks.
const slots = [];
const operations = [];
const slotModel = {
    get count() { return slots.length; },
    get(i) { return slots[i]; },
    remove(i) { operations.push('remove'); slots.splice(i,1); },
    insert(i,row) { operations.push('insert'); slots.splice(i,0,row); },
    move(from,to,count) { operations.push('move'); slots.splice(to,0,...slots.splice(from,count)); }
};
dockModel.syncIds(slotModel,[{id:'a'},{id:'b'}]);
const [slotA,slotB]=slots;
operations.length=0;
for (let i=0;i<300;++i)
    dockModel.syncIds(slotModel,[{id:'a',windows:[{title:String(i)}]},{id:'b'}]);
assert.deepEqual(operations,[]);
assert.equal(slots[0],slotA);
assert.equal(slots[1],slotB);
dockModel.syncIds(slotModel,[{id:'b'},{id:'a'},{id:'c'}]);
assert.equal(slots[0],slotB);
assert.equal(slots[1],slotA);
dockModel.syncIds(slotModel,[{id:'a'},{id:'c'}]);
assert.equal(slots[0],slotA);
assert.equal(slots.length,2);
console.log('Stable dock identities during title storms: PASS');
