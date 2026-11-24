// Original analytic 3D renderer. All surfaces use ray/sphere intersections,
// a tilted equatorial rim and view-dependent lighting, not a 2D sprite image.
export const VERTEX_SOURCE = `
attribute vec2 aPosition;
void main(){gl_Position=vec4(aPosition,0.,1.);}
`;

export const FRAGMENT_SOURCE = `
precision mediump float;
uniform vec2 uResolution;
uniform vec2 uGaze;
uniform vec2 uLean;
uniform float uTime;
uniform float uThinking;
const float SHELL=.92;
const float BODY=.54;
const float EYE=.066;
const float MISS=30.;
vec2 sphereRoots(vec3 o,vec3 d,vec3 c,float r){
  vec3 q=o-c;float b=dot(q,d);float h=b*b-dot(q,q)+r*r;
  if(h<0.)return vec2(MISS);
  h=sqrt(h);return vec2(-b-h,-b+h);
}
float sphereHit(vec3 o,vec3 d,vec3 c,float r){
  vec2 t=sphereRoots(o,d,c,r);
  return t.x>0.?t.x:(t.y>0.?t.y:MISS);
}
float softbox(vec3 r,vec3 dir,float width,float height){
  vec3 right=normalize(cross(vec3(0.,1.,0.),dir));
  vec3 up=normalize(cross(dir,right));
  return smoothstep(.45,.68,dot(r,dir))
    *(1.-smoothstep(width*.75,width,abs(dot(r,right))))
    *(1.-smoothstep(height*.75,height,abs(dot(r,up))));
}
float studio(vec3 r){
  return max(softbox(r,normalize(vec3(-.50,.72,.62)),.18,.44),
    max(.92*softbox(r,normalize(vec3(.62,.63,.56)),.15,.43),
    .72*softbox(r,normalize(vec3(.2,.92,-.32)),.13,.30)));
}
vec3 bodyLight(vec3 n,vec3 d){
  float diff=max(0.,dot(n,normalize(vec3(-.5,.8,.7))));
  float sky=.5+.5*n.y;
  float gloss=studio(reflect(d,n));
  vec3 c=mix(vec3(.075,.045,.66),vec3(.40,.42,1.),diff*.72+sky*.24);
  c+=vec3(.16,.20,.28)*pow(1.-abs(dot(n,-d)),3.);
  return mix(c,vec3(.98,.99,1.),gloss*.76);
}
// Rigid rotation: both eye directions turn together in 3D; studio lights stay fixed.
vec3 turn(vec3 p,float yaw,float pitch){
  float cy=cos(yaw),sy=sin(yaw),cp=cos(pitch),sp=sin(pitch);
  p=vec3(cy*p.x+sy*p.z,p.y,-sy*p.x+cy*p.z);
  return vec3(p.x,cp*p.y+sp*p.z,-sp*p.y+cp*p.z);
}
void main(){
  vec2 uv=(2.*gl_FragCoord.xy-uResolution)/min(uResolution.x,uResolution.y);
  float speed=mix(1.,1.7,uThinking);
  vec3 o=vec3(uv.x,uv.y-.070*sin(uTime*1.7*speed),3.);
  vec3 d=vec3(0.,0.,-1.);
  vec2 outer=sphereRoots(o,d,vec3(0.),SHELL);
  if(outer.x>=MISS){gl_FragColor=vec4(0.);return;}
  vec3 front=o+d*outer.x;
  vec3 n=normalize(front);
  float edge=pow(1.-max(dot(n,-d),0.),2.25);
  // A thin glass shell bends the view gently rather than treating the
  // whole capsule as solid glass. The body and eyes are traced behind it.
  // Independent two-boundary refraction through a finite glass wall.
  const float INNER=.875;
  vec3 throughGlass=refract(d,n,1./1.46);
  vec2 hitInner=sphereRoots(front,throughGlass,vec3(0.),INNER);
  vec3 innerPoint=front+throughGlass*hitInner.x;
  vec3 exitRay=refract(throughGlass,normalize(innerPoint),1.46);
  bool totalReflection=hitInner.x>=MISS||hitInner.x<0.||dot(exitRay,exitRay)<.001;
  vec3 rd=totalReflection?d:normalize(exitRay);
  vec3 ro=totalReflection?front+rd*.008:innerPoint+rd*.008;
  vec3 c=vec3(.050*sin(uTime*1.35*speed)+.085*uGaze.x,.025+.108*sin(uTime*2.0*speed)+.065*uGaze.y,0.);
  float t=totalReflection?MISS:sphereHit(ro,rd,c,BODY);
  vec3 color=vec3(.72,.77,.84);
  float opacity=.055+.11*edge;
  bool hasBody=t<MISS;
  if(hasBody){color=bodyLight(normalize(ro+rd*t-c),rd);opacity=1.;}
  float blink=abs(mod(uTime*speed+1.0,5.3)-2.65);
  float eyeRadius=EYE*mix(.32,1.,smoothstep(0.,.14,blink));
  // Equal-radius 3D eye spheres: no bars, headset, or accessories.
  float yaw=.64*uGaze.x;
  float pitch=.46*uGaze.y;
  vec3 e1=c+BODY*turn(normalize(vec3(-.34,.19,1.)),yaw,pitch);
  vec3 e2=c+BODY*turn(normalize(vec3( .34,.19,1.)),yaw,pitch);
  float te1=totalReflection?MISS:sphereHit(ro,rd,e1,eyeRadius);
  float te2=totalReflection?MISS:sphereHit(ro,rd,e2,eyeRadius);
  float te=min(te1,te2);
  if(te<t){
    vec3 en=normalize(ro+rd*te-(te1<te2?e1:e2));
    color=mix(vec3(.76,.80,.96),vec3(1.),.65+.35*max(0.,en.y));
    t=te;opacity=1.;hasBody=true;
  }
  // Tilt the actual glass equator, independent of the inner face turn.
  // Keep a positive z component so the ray/plane intersection stays stable.
  vec3 axis=normalize(vec3(-.36*uLean.x,.94,.34-.23*uLean.y));
  float plane=dot(front,axis);
  // Lower hemisphere: soft transmissive/frosted silver, still revealing the blue body.
  float lower=1.-smoothstep(-.025,.025,plane);
  float frost=lower*(.17+.33*edge+.15*smoothstep(.0,.8,-front.y));
  color=mix(color,vec3(.76,.80,.87),frost*(hasBody?.38:1.));
  opacity=max(opacity,lower*(.22+.48*edge));
  // The seam is a circle in the actual equatorial plane. Its rear arc
  // is occluded by the body, so it reads as a 3D glass hemisphere.
  float tr=-dot(o,axis)/dot(d,axis);
  vec3 rp=o+d*tr;
  float ring=1.-smoothstep(.006,.019,abs(length(rp)-SHELL));
  float ring2=1.-smoothstep(.003,.012,abs(length(rp)-(SHELL-.045)));
  float ringVisible=(!hasBody || tr<outer.x+t+.025)?1.:0.;
  float rim=max(ring,.64*ring2)*ringVisible;
  // Total internal reflection creates an inner bright glass band.
  if(totalReflection){color=mix(color,vec3(.82,.87,.95),.55);opacity=max(opacity,.56);}
  float outline=smoothstep(.70,.94,edge);
  float spec=studio(reflect(d,n))*(.64+.36*edge);
  // Reflections are view-dependent and silver edges remain visible on white UI.
  color=mix(color,vec3(.42,.49,.61),outline*.56);
  color=mix(color,vec3(.97,.99,1.),max(spec,rim*.83));
  opacity=max(opacity,max(outline*.85,max(spec*.94,rim*.94)));
  gl_FragColor=vec4(color,clamp(opacity,0.,1.));
}
`;

export interface SpriteFrame {
  time: number; thinking: boolean; gazeX: number; gazeY: number; leanX?: number; leanY?: number;
}

/** One fullscreen triangle strip; the fragment shader traces actual 3D surfaces. */
export function createSpriteRenderer(canvas: HTMLCanvasElement) {
  let gl: WebGLRenderingContext | null;
  try { gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: false, antialias: true }); }
  catch { return null; }
  if (!gl) return null;
  const vs=gl.createShader(gl.VERTEX_SHADER), fs=gl.createShader(gl.FRAGMENT_SHADER);
  const program=gl.createProgram(), buffer=gl.createBuffer();
  let disposed = false;
  function dispose() {
    if (disposed) return;
    disposed = true;
    if(buffer)gl!.deleteBuffer(buffer);
    if(program)gl!.deleteProgram(program);
    if(vs)gl!.deleteShader(vs);
    if(fs)gl!.deleteShader(fs);
  }
  if(!vs||!fs||!program||!buffer){dispose();return null;}
  gl.shaderSource(vs,VERTEX_SOURCE);gl.compileShader(vs);
  gl.shaderSource(fs,FRAGMENT_SOURCE);gl.compileShader(fs);
  if(!gl.getShaderParameter(vs,gl.COMPILE_STATUS)||!gl.getShaderParameter(fs,gl.COMPILE_STATUS)){
    dispose();return null;
  }
  gl.attachShader(program,vs);gl.attachShader(program,fs);gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS)){dispose();return null;}
  gl.useProgram(program);gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),gl.STATIC_DRAW);
  const pos=gl.getAttribLocation(program,'aPosition');
  if(pos<0){dispose();return null;}
  gl.enableVertexAttribArray(pos);gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);
  const resolution=gl.getUniformLocation(program,'uResolution');
  const time=gl.getUniformLocation(program,'uTime');
  const gaze=gl.getUniformLocation(program,'uGaze');
  const lean=gl.getUniformLocation(program,'uLean');
  const thinking=gl.getUniformLocation(program,'uThinking');
  return {
    draw(frame: SpriteFrame): boolean {
      if (disposed || gl.isContextLost()) return false;
      try {
      gl.viewport(0,0,canvas.width,canvas.height);
      gl.uniform2f(resolution,canvas.width,canvas.height);
      gl.uniform1f(time,frame.time);gl.uniform2f(gaze,frame.gazeX,frame.gazeY);
      gl.uniform2f(lean,frame.leanX??frame.gazeX,frame.leanY??frame.gazeY);
      gl.uniform1f(thinking,frame.thinking?1:0);
      gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
      return !gl.isContextLost();
      } catch { return false; }
    }, dispose,
  };
}
