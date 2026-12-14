const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../../frontend/static/energy.js'),'utf8');
class Element{
  constructor(){this.listeners={};this.children=[];this.value='';this.disabled=false;this.checked=false;this.dataset={};this.style={};this.attributes={};}
  addEventListener(type,fn){(this.listeners[type]??=[]).push(fn);}
  fire(type){return Promise.all((this.listeners[type]||[]).map(fn=>fn({target:this,preventDefault(){}})));}
  requestSubmit(){return this.fire('submit');}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=children;}
  setAttribute(key,value){this.attributes[key]=value;}
  close(){} focus(){}
}
function harness(respond,{saved,language='en'}={}){
  const elements=new Map(),element=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
  for(const [key,value] of Object.entries({case:'amitie_07_04',method:'nwp_corrected',load:'1',soc:'60'}))element('#'+key).value=value;
  const checks=['equipment','fuel','water'].map(key=>{const box=element('[data-check='+key+']');box.dataset.check=key;return box;});
  const storage=new Map([['africast.language',language]]);if(saved)storage.set('africast.energy.plan',saved);
  const events=[],calls=[];const window={dispatchEvent(event){events.push(event);}};let key=0;
  vm.runInNewContext(source,{window,document:{documentElement:{},querySelector:element,querySelectorAll:selector=>selector==='[data-check]'?checks:[],getElementById:id=>element('#'+id),createElement:()=>new Element(),createElementNS:()=>new Element()},localStorage:{getItem:key=>storage.get(key)||null,setItem:(key,val)=>storage.set(key,val),removeItem:key=>storage.delete(key)},CustomEvent:class{constructor(type,{detail}){this.type=type;this.detail=detail;}},crypto:{randomUUID:()=>`test-key-${++key}`},fetch:async(url,options)=>{calls.push({url,options});const body=await respond(url,options);if(body?.__error)return{ok:false,status:body.status,json:async()=>({detail:body.detail})};return{ok:true,status:200,json:async()=>body};}},{filename:'energy.js'});
  return{element,checks,storage,events,calls,window,current:()=>events.filter(e=>e.type==='energy:plan').at(-1)?.detail.plan,controls:()=>events.filter(e=>e.type==='energy:controls').at(-1)?.detail};
}
function deferred(){let resolve,reject;const promise=new Promise((res,rej)=>{resolve=res;reject=rej;});return{promise,resolve,reject};}
async function settle(){for(let i=0;i<5;i++)await new Promise(resolve=>setImmediate(resolve));}
module.exports={harness,deferred,settle};
