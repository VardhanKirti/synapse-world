import { useFrame, useThree } from '@react-three/fiber';
import { useMemo, useRef } from 'react';
import * as THREE from 'three';
import { clockAt } from '../clock';
import { useWorldStore } from '../store';

/** Shared, mutable sky state (read every frame by lights, ocean, citizens, lamps). Driven by the simulation clock:
 *  06:00-18:00 IST is day; the switch is automatic and smooth (dawn/dusk). */
export const sky = {
  hours: 12, day: 1, night: 0, twilight: 0,
  sunDir: new THREE.Vector3(.4, .8, .35).normalize(), moonDir: new THREE.Vector3(-.4, -.8, -.35).normalize(),
};

const smooth = (a: number, b: number, x: number) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
export function updateSky(hours: number) {
  const a = (hours - 6) / 12 * Math.PI;
  sky.hours = hours;
  sky.sunDir.set(Math.cos(a), Math.sin(a) * .95, .38).normalize();
  sky.moonDir.copy(sky.sunDir).multiplyScalar(-1);
  sky.day = smooth(-.06, .28, sky.sunDir.y);
  sky.night = 1 - sky.day;
  sky.twilight = Math.max(0, 1 - Math.abs(sky.sunDir.y) * 4.2);
}

/** Hours of the day as a smooth value: the store ticks every ~0.5 s, so interpolate between ticks. */
function useSmoothHours() {
  const ref = useRef({ tick: -1, t0: 0, hours: 12 });
  return (now: number) => {
    const tick = useWorldStore.getState().tick, r = ref.current;
    if (tick !== r.tick) { r.tick = tick; r.t0 = now; }
    const frac = Math.min(1, (now - r.t0) / .5);
    const c = clockAt(tick); const h = c.hours + frac * 5 / 60;
    r.hours += (((h - r.hours + 36) % 24) - 12) * .25; r.hours = (r.hours + 24) % 24;
    if (Math.abs(((h - r.hours + 36) % 24) - 12) > 1) r.hours = h;
    return r.hours;
  };
}

const DOME_V = `varying vec3 vDir; void main(){ vDir = normalize(position); vec4 p = modelViewMatrix * vec4(position,1.); gl_Position = projectionMatrix * p; gl_Position.z = gl_Position.w; }`;
const DOME_F = `
  uniform vec3 sunDir; uniform vec3 moonDir; uniform float day; uniform float twi; uniform float time; varying vec3 vDir;
  float h21(vec2 p){ p = fract(p*vec2(123.34,456.21)); p += dot(p,p+45.32); return fract(p.x*p.y); }
  void main(){
    vec3 d = normalize(vDir); float up = clamp(d.y,0.,1.);
    vec3 zenD = vec3(.16,.38,.78), horD = vec3(.74,.84,.92), zenN = vec3(.012,.025,.075), horN = vec3(.075,.12,.22);
    vec3 zen = mix(zenN, zenD, day), hor = mix(horN, horD, day);
    vec3 col = mix(hor, zen, pow(up, .55));
    float sd = max(dot(d, normalize(sunDir)), 0.);
    col += vec3(1.,.55,.25) * pow(sd, 6.) * twi * .9 * (1. - up*.6);       // dawn / dusk glow around the sun
    col += vec3(1.,.9,.7) * pow(sd, 900.) * 18. * day;                      // sun disc
    col += vec3(1.,.9,.7) * pow(sd, 40.) * .25 * day;
    float md = max(dot(d, normalize(moonDir)), 0.);
    float moon = smoothstep(.99935, .99965, md);
    col += vec3(.85,.9,1.) * moon * 2.2 * (1.-day) + vec3(.35,.45,.7) * pow(md, 220.) * .5 * (1.-day);
    if (d.y > 0.) { vec2 g = floor(vec2(atan(d.x,d.z)*220., d.y*220.)); float s = h21(g); float star = step(.9965, s) * (.5 + .5*sin(time*2. + s*60.));
      col += vec3(.9,.95,1.) * star * (1.-day) * smoothstep(.0,.2,d.y) * 1.4; }
    gl_FragColor = vec4(col, 1.);
  }`;

/** Drives the whole look of the world from the clock: sky dome, fog, exposure, IBL strength, glowing windows. */
export function DayNight({ envIntensity }: { envIntensity: number }) {
  const { scene, gl } = useThree();
  const hours = useSmoothHours();
  const dome = useRef<THREE.Mesh>(null);
  const emissiveClock = useRef(0);
  const mat = useMemo(() => new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, depthTest: false, fog: false, toneMapped: false,
    uniforms: { sunDir: { value: sky.sunDir }, moonDir: { value: sky.moonDir }, day: { value: 1 }, twi: { value: 0 }, time: { value: 0 } },
    vertexShader: DOME_V, fragmentShader: DOME_F,
  }), []);
  const dayFog = useMemo(() => new THREE.Color('#b9cad2'), []), nightFog = useMemo(() => new THREE.Color('#101a30'), []), duskFog = useMemo(() => new THREE.Color('#c79a86'), []);
  const tmp = useMemo(() => new THREE.Color(), []);
  useFrame(({ camera, clock }) => {
    updateSky(hours(clock.elapsedTime));
    mat.uniforms.day.value = sky.day; mat.uniforms.twi.value = sky.twilight; mat.uniforms.time.value = clock.elapsedTime;
    if (dome.current) { dome.current.position.copy(camera.position); dome.current.scale.setScalar(Math.min(camera.far * .8, 2200)); }
    if (scene.fog) { tmp.copy(nightFog).lerp(dayFog, sky.day).lerp(duskFog, sky.twilight * .35 * sky.day * (1 - sky.day) * 4); (scene.fog as THREE.FogExp2).color.copy(tmp); (scene.fog as THREE.FogExp2).density = .0030 + .0006 * sky.night; }
    gl.toneMappingExposure = .95 + .38 * sky.night;
    scene.environmentIntensity = envIntensity * (.2 + .8 * sky.day);
    emissiveClock.current += 1;
    if (emissiveClock.current % 12 === 0) {
      const f = 1 + 3.2 * sky.night;
      scene.traverse(o => {
        const m = (o as THREE.Mesh).material as THREE.MeshStandardMaterial | THREE.MeshStandardMaterial[] | undefined; if (!m) return;
        for (const mm of Array.isArray(m) ? m : [m]) {
          if (!mm.emissive || mm.emissive.getHex() === 0) continue;
          if (mm.userData.baseE === undefined) mm.userData.baseE = mm.emissiveIntensity;
          mm.emissiveIntensity = mm.userData.baseE * f;
        }
      });
    }
  });
  return <mesh ref={dome} renderOrder={-1000} frustumCulled={false}><sphereGeometry args={[1, 32, 20]} /><primitive object={mat} attach="material" /></mesh>;
}
