import { useState } from 'react';
import type { AcademicProfile } from './chatApi.ts';

export function AcademicProfileForm({profile,disabled,save}:{profile:AcademicProfile|null;disabled:boolean;save:(value:AcademicProfile)=>Promise<void>}) {
  const [editing,setEditing]=useState(profile===null);
  const [draft,setDraft]=useState<AcademicProfile>(profile??{});
  const [error,setError]=useState('');
  const [saving,setSaving]=useState(false);
  async function submit(value:AcademicProfile){
    if(disabled||saving)return;
    setSaving(true);setError('');
    try { await save(value);setEditing(false); }
    catch { setError('학적 정보를 저장하지 못했어요. 최신 설정을 다시 조회한 뒤 확인해 주세요.'); }
    finally {setSaving(false);}
  }
  const numeric=(key:'year'|'completed_credits'|'previous_term_gpa'|'gpa_scale',label:string,min:number,max:number,step:number)=>
    <label style={{display:'grid',gap:4}}>{label}<input type="number" min={min} max={max} step={step} value={draft[key]??''} onChange={e=>setDraft(p=>({...p,[key]:e.target.value===''?null:Number(e.target.value)}))}/></label>;
  const statusLabels={enrolled:'재학',on_leave:'휴학',graduated:'졸업',other:'기타'};
  return <section className="hpc-side-card" aria-label="기본 학적 정보">
    <h3>기본 학적 정보</h3>
    <p>입력한 정보만 지원 자격 판단에 사용해요. 모든 항목은 선택입니다.</p>
    {editing?<form onSubmit={e=>{e.preventDefault();void submit(draft);}} style={{display:'grid',gap:8}}>
      <fieldset disabled={disabled||saving} style={{display:'grid',gap:8,border:0,padding:0}}>
        <label style={{display:'grid',gap:4}}>학과<input maxLength={120} value={draft.department??''} onChange={e=>setDraft(p=>({...p,department:e.target.value.trim()?e.target.value:null}))}/></label>
        {numeric('year','학년',1,10,1)}
        <label style={{display:'grid',gap:4}}>학적 상태<select value={draft.enrollment_status??''} onChange={e=>setDraft(p=>({...p,enrollment_status:(e.target.value||null) as AcademicProfile['enrollment_status']}))}>
          <option value="">미입력</option>{Object.entries(statusLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}
        </select></label>
        {numeric('completed_credits','취득 학점',0,500,1)}
        {numeric('previous_term_gpa','직전 학기 평점',0,5,0.01)}
        {numeric('gpa_scale','평점 만점',0.01,5,0.01)}
        <small>평점 만점이 없으면 만점이 필요한 지원 조건은 확인 필요로 처리할 수 있어요.</small>
        <button className="hpc-btn" type="submit">기본 정보 저장</button>
        {profile===null?<button className="hpc-btn" type="button" onClick={()=>void submit({})}>나중에 입력</button>:
          <button className="hpc-btn" type="button" onClick={()=>{setDraft(profile);setEditing(false);}}>취소</button>}
      </fieldset>
    </form>:<>
      <p>{[profile?.department,profile?.year!=null?profile.year+'학년':null,profile?.enrollment_status?statusLabels[profile.enrollment_status]:null].filter(Boolean).join(' · ')||'미입력'}</p>
      <button type="button" className="hpc-btn" disabled={disabled||saving} onClick={()=>setEditing(true)}>기본 정보 수정</button>
    </>}
    {error&&<p role="alert">{error}</p>}
  </section>;
}
