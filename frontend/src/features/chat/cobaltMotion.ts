// Independent implementation informed by the Originkit Cobalt Sprite interaction design.
// Angles are measured relative to the stationary sprite; the glass has its own inertia.
export const neutral = { faceX:0, faceY:0, glassX:0, glassY:0 };
export type MotionPose = typeof neutral;
const limit=(n:number)=>Math.max(-1,Math.min(1,n));
const radians=(n:number)=>n*Math.PI/180;
export function pointerPose(dx:number,dy:number,radius:number):MotionPose {
  if(!Number.isFinite(dx)||!Number.isFinite(dy)||!Number.isFinite(radius)||radius<=0)return {...neutral};
  const x=dx/radius,y=dy/radius,depth=1.6;
  return {
    faceX:limit(Math.atan2(x,depth)/radians(38)),
    faceY:limit(Math.atan2(y,Math.hypot(x,depth))/radians(38)),
    glassX:limit(x/2.5),glassY:limit(y/2.5),
  };
}
export function advancePose(pose:MotionPose,target:MotionPose,dt:number):MotionPose {
  const elapsed=Math.max(0,Math.min(dt,.1));
  const f=1-Math.exp(-elapsed/.09),g=1-Math.exp(-elapsed/.35);
  return {faceX:pose.faceX+(target.faceX-pose.faceX)*f,faceY:pose.faceY+(target.faceY-pose.faceY)*f,
    glassX:pose.glassX+(target.glassX-pose.glassX)*g,glassY:pose.glassY+(target.glassY-pose.glassY)*g};
}
export function poseMoving(a:MotionPose,b:MotionPose) {
  return Math.max(Math.abs(a.faceX-b.faceX),Math.abs(a.faceY-b.faceY),Math.abs(a.glassX-b.glassX),Math.abs(a.glassY-b.glassY))>.002;
}
