import type { AcademicProfile, ConfirmedSnapshot } from './chatApi.ts';

export function hasAcademicProfile(profile?:AcademicProfile|null):boolean {
  return Boolean(profile && (profile.department?.trim() || profile.year!=null || profile.enrollment_status!=null ||
    profile.completed_credits!=null || profile.previous_term_gpa!=null || profile.gpa_scale!=null));
}
export function academicProfileSummary(profile?:AcademicProfile|null):string {
  if(!hasAcademicProfile(profile))return '학과와 학년을 알려주면 지원 자격을 확인하는 데 도움이 돼요.';
  const status={enrolled:'재학',on_leave:'휴학',graduated:'졸업',other:'기타'};
  return [profile?.department?.trim(),profile?.year!=null?profile.year+'학년':null,
    profile?.enrollment_status?status[profile.enrollment_status]:null,
    profile?.completed_credits!=null?profile.completed_credits+'학점':null,
    profile?.previous_term_gpa!=null?'평점 '+profile.previous_term_gpa+(profile.gpa_scale!=null?'/'+profile.gpa_scale:''):null,
    profile?.previous_term_gpa==null&&profile?.gpa_scale!=null?'만점 '+profile.gpa_scale:null].filter(Boolean).join(' · ');
}
/** Same authenticated owner only; reject stale responses from overlapping GETs. */
export function newerSnapshot(current:ConfirmedSnapshot|null,incoming:ConfirmedSnapshot):ConfirmedSnapshot {
  return current && current.preference_version>=incoming.preference_version ? current : incoming;
}
const dismissalKey=(owner:string)=>'haksapick.profile-intro.dismissed:'+encodeURIComponent(owner);
/** Browser-tab preference only; never persists academic data or sends a DB mutation. */
export function readProfileDismissal(owner:string):boolean {
  try{return sessionStorage.getItem(dismissalKey(owner))==='1';}catch{return false;}
}
export function rememberProfileDismissal(owner:string):void {
  try{sessionStorage.setItem(dismissalKey(owner),'1');}catch{/* storage may be blocked; in-memory state still works */}
}
