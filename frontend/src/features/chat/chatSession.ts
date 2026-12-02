import { parseChatResponse } from './chatApi.ts';
import type { Entry } from './ChatPanel.tsx';
// Tab-local, per authenticated subject. No token, API key or cross-user state.
// Bounded completed history; unfinished request is never replayed automatically.
const key=(owner:string)=>'haksapick.chat.v1:'+encodeURIComponent(owner);
export function loadChatSession(owner?:string):Entry[]{
  if(!owner||typeof sessionStorage==='undefined')return [];
  try{
    const raw=JSON.parse(sessionStorage.getItem(key(owner))??'[]');
    if(!Array.isArray(raw)||raw.length>80)return [];
    const ids=new Set<number>();
    return raw.map((e:Entry)=>{
      if(!e||!Number.isSafeInteger(e.id)||e.id<=0||ids.has(e.id)||!['user','assistant'].includes(e.role)||typeof e.text!=='string'||e.text.length>2000)
        throw Error('invalid cached entry');
      ids.add(e.id);
      const answer=e.role==='assistant'&&e.answer?parseChatResponse(e.answer):undefined;
      const state=e.proposalStatus;
      const validStatus=state&&['pending','approved','cancelled','superseded','verification-needed'].includes(state)?state:undefined;
      const targetLabels=e.targetLabels&&typeof e.targetLabels==='object'?Object.fromEntries(Object.entries(e.targetLabels).filter(([k,v])=>k.length<=128&&typeof v==='string'&&v.length<=300)):undefined;
      return {id:e.id,role:e.role,text:e.text,answer,proposalStatus:answer?.decision==='propose'?validStatus:undefined,
        proposalDisplayAt:Number.isSafeInteger(e.proposalDisplayAt)?e.proposalDisplayAt:undefined,targetLabels,failed:e.role==='user'&&e.failed===true};
    });
  }catch{return [];}
}
export function saveChatSession(owner:string|undefined,entries:Entry[]){
  if(!owner||typeof sessionStorage==='undefined')return;
  try{sessionStorage.setItem(key(owner),JSON.stringify(entries.slice(-80)));}catch{/* storage disabled/quota: in-memory still works */}
}
export function clearChatSession(owner?:string){
  if(!owner||typeof sessionStorage==='undefined')return;
  try{sessionStorage.removeItem(key(owner));}catch{/* storage disabled */}
}
