import { useEffect, useRef, useState } from 'react';
import { AcademicProfileForm } from './AcademicProfileForm.tsx';
import type { AcademicProfile, ConfirmedSnapshot } from './chatApi.ts';
import { hasAcademicProfile } from './profileOnboardingState.ts';

function GraduationIcon(){return <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m2 10 10-5 10 5-10 5-10-5Z"/><path d="M6 12v5c3 3 9 3 12 0v-5M22 10v6"/></svg>;}
export function ProfileOnboarding({onOpen,onDismiss}:{onOpen:()=>void;onDismiss:()=>void}){
  return <section className="hw-profile-intro" aria-label="개인화 설정 안내">
    <div className="hw-profile-intro-icon"><GraduationIcon/></div>
    <div className="hw-profile-intro-copy"><span className="hw-profile-eyebrow">맞춤 추천</span>
      <h2>나에게 맞는 소식을 찾아보세요</h2>
      <p>학과와 학년을 알려주면 지원 조건을 더 잘 확인할 수 있어요. 지금 입력하지 않아도 괜찮아요.</p>
    </div>
    <div className="hw-profile-intro-actions"><button className="hw-profile-primary" type="button" onClick={onOpen}>내 정보 설정 <span aria-hidden="true">→</span></button>
      <button className="hw-profile-secondary" type="button" onClick={onDismiss}>나중에</button></div>
    <button className="hw-profile-icon-button hw-profile-intro-dismiss" aria-label="개인화 안내 닫기" type="button" onClick={onDismiss}>×</button>
  </section>;
}
export function ProfileDrawer({snapshot,error,onRetry,onDismiss,onSkip,save}:{snapshot:ConfirmedSnapshot|null;error:boolean;onRetry:()=>void;onDismiss:()=>void;onSkip?:()=>void;save:(value:AcademicProfile)=>Promise<void>}){
  const ref=useRef<HTMLDialogElement>(null);
  const opener=useRef<HTMLElement|null>(null);
  const [saving,setSaving]=useState(false);
  useEffect(()=>{
    const dialog=ref.current;
    if(dialog && !dialog.open){opener.current=document.activeElement as HTMLElement|null;dialog.showModal();}
    return ()=>{
      // React strict effects may re-run; do not close a live dialog during that cleanup.
      const previous=opener.current;
      queueMicrotask(()=>{if(!dialog?.isConnected&&previous?.isConnected)previous.focus();});
    };
  },[]);
  function close(){if(!saving){ref.current?.close();onDismiss();}}
  return <dialog ref={ref} className="hw-profile-drawer" aria-labelledby="hw-profile-drawer-title"
    onCancel={e=>{e.preventDefault();close();}}
    onClick={e=>{if(e.target===ref.current){const r=e.currentTarget.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close();}}}>
    <div className="hw-profile-drawer-content">
      <header className="hw-profile-drawer-header">
        <span className="hw-profile-intro-icon"><GraduationIcon/></span>
        <button type="button" className="hw-profile-icon-button" aria-label="학적 정보 설정 닫기" disabled={saving} onClick={close}>×</button>
      </header>
      <h2 id="hw-profile-drawer-title" tabIndex={-1}>내 정보</h2>
      <p className="hw-profile-drawer-description">입력한 학적 정보는 지원 자격을 확인하는 데 사용해요. 모든 항목은 선택이고 언제든 수정할 수 있어요.</p>
      {error?<div className="hw-profile-error" role="alert">정보를 불러오지 못했어요. <button type="button" onClick={onRetry}>다시 불러오기</button></div>:
        snapshot?<AcademicProfileForm key={snapshot.preference_version} profile={snapshot.academic_profile??null} disabled={false}
          save={save} onDismiss={()=>{if(!hasAcademicProfile(snapshot.academic_profile))onSkip?.();close();}} onSavingChange={setSaving} onRetry={onRetry}/>:<p role="status">정보를 불러오는 중…</p>}
      <p className="hw-profile-privacy">입력하지 않은 정보는 추정하지 않아요. 자격을 판단하기 어려운 공지는 ‘확인 필요’로 안내해요.</p>
    </div>
  </dialog>;
}
