import { useState } from 'react';
import type { AcademicProfile } from './chatApi.ts';
import { hasAcademicProfile } from './profileOnboardingState.ts';

type Props={profile:AcademicProfile|null;disabled:boolean;save:(value:AcademicProfile)=>Promise<void>;
  onDismiss?:()=>void;onSavingChange?:(saving:boolean)=>void;onRetry?:()=>void};
export function AcademicProfileForm({profile,disabled,save,onDismiss,onSavingChange,onRetry}:Props) {
  const [draft,setDraft]=useState<AcademicProfile>(profile??{});
  const [advanced,setAdvanced]=useState(Boolean(profile?.completed_credits!=null||profile?.previous_term_gpa!=null||profile?.gpa_scale!=null));
  const [error,setError]=useState('');
  const [saving,setSaving]=useState(false);
  async function submit(){
    if(disabled||saving)return;
    if(draft.previous_term_gpa!=null && draft.gpa_scale!=null && draft.previous_term_gpa>draft.gpa_scale){
      setAdvanced(true);setError('직전 학기 평점이 만점보다 높아요. 다시 확인해 주세요.');return;
    }
    if(!hasAcademicProfile(draft)&&!hasAcademicProfile(profile)&&onDismiss){onDismiss();return;}
    setSaving(true);onSavingChange?.(true);setError('');
    try { await save({...draft,department:draft.department?.trim()||null}); }
    catch { setError('정보를 저장하지 못했어요. 다시 불러온 후 저장해 주세요.'); }
    finally {setSaving(false);onSavingChange?.(false);}
  }
  const numeric=(key:'completed_credits'|'previous_term_gpa'|'gpa_scale',label:string,min:number,max:number,step:number,placeholder:string)=>
    <label className="hw-profile-field">{label}<input type="number" min={min} max={max} step={step} placeholder={placeholder}
      list={key==='gpa_scale'?'hw-profile-scales':undefined} value={draft[key]??''}
      onChange={e=>setDraft(p=>({...p,[key]:e.target.value===''?null:Number(e.target.value)}))}/></label>;
  const statusLabels={enrolled:'재학',on_leave:'휴학',graduated:'졸업',other:'기타'};
  return <form className="hw-profile-form" onSubmit={e=>{e.preventDefault();void submit();}} onInvalidCapture={()=>setAdvanced(true)} aria-label="기본 학적 정보">
    <fieldset disabled={disabled||saving}>
      <div className="hw-profile-section-label">기본 정보 <span>모든 항목은 선택</span></div>
      <label className="hw-profile-field">학과<input maxLength={120} placeholder="예: 컴퓨터공학과" value={draft.department??''}
        onChange={e=>setDraft(p=>({...p,department:e.target.value}))}/></label>
      <div className="hw-profile-field-grid">
        <label className="hw-profile-field">학년<select value={draft.year??''} onChange={e=>setDraft(p=>({...p,year:e.target.value?Number(e.target.value):null}))}>
          <option value="">선택 안 함</option>{Array.from({length:4},(_,i)=><option key={i+1} value={i+1}>{i+1}학년</option>)}<optgroup label="초과 학년">{Array.from({length:6},(_,i)=><option key={i+5} value={i+5}>{i+5}학년</option>)}</optgroup>
        </select></label>
        <label className="hw-profile-field">학적 상태<select value={draft.enrollment_status??''} onChange={e=>setDraft(p=>({...p,enrollment_status:(e.target.value||null) as AcademicProfile['enrollment_status']}))}>
          <option value="">선택 안 함</option>{Object.entries(statusLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}
        </select></label>
      </div>
      <div className="hw-profile-advanced">
        <button type="button" className="hw-profile-disclosure" aria-expanded={advanced} aria-controls="hw-profile-extra" onClick={()=>setAdvanced(v=>!v)}>
          <span><strong>학점 및 성적 (선택)</strong><small>학점이나 성적 기준을 확인할 때 사용해요.</small></span>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d={advanced?'m6 15 6-6 6 6':'m6 9 6 6 6-6'}/></svg>
        </button>
        <div id="hw-profile-extra" hidden={!advanced} className="hw-profile-extra">
          {numeric('completed_credits','취득 학점',0,500,1,'예: 110')}
          <div className="hw-profile-field-grid">
            {numeric('previous_term_gpa','직전 학기 평점',0,5,0.01,'예: 3.8')}
            {numeric('gpa_scale','평점 만점',0.01,5,0.01,'예: 4.5')}
          </div>
          <datalist id="hw-profile-scales"><option value="4.0"/><option value="4.3"/><option value="4.5"/><option value="5.0"/></datalist>
          <small className="hw-profile-help">만점을 입력하지 않으면 성적 기준을 확인하기 어려울 수 있어요.</small>
        </div>
      </div>
      {error&&<div className="hw-profile-error" role="alert">{error}{onRetry&&<button type="button" onClick={onRetry}>다시 불러오기</button>}</div>}
      <div className="hw-profile-form-actions">
        <button type="submit" className="hw-profile-primary" disabled={disabled||saving}>{saving?'저장하는 중…':!onDismiss&&!hasAcademicProfile(profile)&&!hasAcademicProfile(draft)?'나중에 입력':'저장'}</button>
        {onDismiss&&<button type="button" className="hw-profile-secondary" onClick={onDismiss}>{hasAcademicProfile(profile)?'취소':'나중에 입력'}</button>}
      </div>
    </fieldset>
  </form>;
}
