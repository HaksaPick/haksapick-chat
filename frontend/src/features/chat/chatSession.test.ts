import test from 'node:test';
import assert from 'node:assert/strict';
import { loadChatSession, saveChatSession, clearChatSession } from './chatSession.ts';

test('tab chat state is scoped to owner and clearable',()=>{
  const values=new Map<string,string>();
  Object.defineProperty(globalThis,'sessionStorage',{configurable:true,value:{
    getItem:(k:string)=>values.get(k)??null,setItem:(k:string,v:string)=>values.set(k,v),removeItem:(k:string)=>values.delete(k)}});
  try{
    saveChatSession('alice',[{id:1,role:'user',text:'로봇 관련 공지',failed:true}]);
    assert.equal(loadChatSession('alice')[0].failed,true);
    assert.deepEqual(loadChatSession('bob'),[]);
    clearChatSession('alice');
    assert.deepEqual(loadChatSession('alice'),[]);
  }finally{Reflect.deleteProperty(globalThis,'sessionStorage');}
});
