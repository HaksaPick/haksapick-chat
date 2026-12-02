import test from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { AcademicProfileForm } from './AcademicProfileForm.tsx';
import { ProfileOnboarding, ProfileDrawer } from './ProfileOnboarding.tsx';
import { hasAcademicProfile, academicProfileSummary, newerSnapshot, readProfileDismissal, rememberProfileDismissal } from './profileOnboardingState.ts';

test('missing or empty academic profile is optional; zero is valid academic data',()=>{
  assert.equal(hasAcademicProfile(null),false);
  assert.equal(hasAcademicProfile({department:'  ',year:null}),false);
  assert.equal(hasAcademicProfile({completed_credits:0}),true);
  assert.match(academicProfileSummary({year:4,enrollment_status:'enrolled'}),/4학년 · 재학/);
});
test('stale profile fetch cannot overwrite a newer confirmed version',()=>{
  const initial={preference_version:0,conditions:[],academic_profile:null};
  const saved={preference_version:1,conditions:[],academic_profile:{year:4}};
  assert.equal(newerSnapshot(initial,saved),saved);
  assert.equal(newerSnapshot(saved,initial),saved);
  assert.equal(newerSnapshot(saved,saved),saved);
});
test('onboarding is optional and drawer exposes a labelled dialog',()=>{
  const html=renderToStaticMarkup(createElement(ProfileOnboarding,{onOpen:()=>{},onDismiss:()=>{}}));
  assert.match(html,/나중에/);assert.match(html,/내 정보 설정/);assert.doesNotMatch(html,/<form/);
  const drawer=renderToStaticMarkup(createElement(ProfileDrawer,{snapshot:null,error:false,onRetry:()=>{},onDismiss:()=>{},save:async()=>{}}));
  assert.match(drawer,/<dialog/);assert.match(drawer,/aria-labelledby="hw-profile-drawer-title"/);
});
test('form presents optional basic fields and collapses advanced ones for a new profile',()=>{
  const html=renderToStaticMarkup(createElement(AcademicProfileForm,{profile:null,disabled:false,save:async()=>{},onDismiss:()=>{}}));
  assert.match(html,/aria-expanded="false"/);assert.match(html,/id="hw-profile-extra" hidden=""/);
  assert.match(html,/나중에 입력/);assert.doesNotMatch(html,/required=""/);
  const existing=renderToStaticMarkup(createElement(AcademicProfileForm,{profile:{completed_credits:0},disabled:false,save:async()=>{}}));
  assert.match(existing,/aria-expanded="true"/);
});

test('dismissal is scoped to the tab and authenticated owner and does not contain academic data',()=>{
  const original=Object.getOwnPropertyDescriptor(globalThis,'sessionStorage');
  const stored=new Map<string,string>();
  Object.defineProperty(globalThis,'sessionStorage',{configurable:true,value:{
    getItem:(key:string)=>stored.get(key)??null,setItem:(key:string,value:string)=>{stored.set(key,value);}
  }});
  try{
    rememberProfileDismissal('owner-a');
    assert.equal(readProfileDismissal('owner-a'),true);
    assert.equal(readProfileDismissal('owner-b'),false);
    rememberProfileDismissal('owner-b');
    assert.equal(readProfileDismissal('owner-a'),true);
    assert.deepEqual([...stored.values()],['1','1']);
  }finally{
    if(original)Object.defineProperty(globalThis,'sessionStorage',original);
    else Reflect.deleteProperty(globalThis,'sessionStorage');
  }
});
