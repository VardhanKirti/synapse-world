import { useFrame, useThree } from '@react-three/fiber';
import { useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { Sky } from 'three/addons/objects/Sky.js';
import { sky } from './DayNight';
import { RGBELoader } from 'three/addons/loaders/RGBELoader.js';

export const SUN_ELEVATION_DEG = 34, SUN_AZIMUTH_DEG = 128;
export const SUN_DIR = new THREE.Vector3().setFromSphericalCoords(1, THREE.MathUtils.degToRad(90 - SUN_ELEVATION_DEG), THREE.MathUtils.degToRad(SUN_AZIMUTH_DEG));
export const FOG_COLOR = '#b9cad2';

/** Image-based lighting: a Preetham sky (or an .hdr from the manifest) is filtered by PMREMGenerator
 * and used as scene.environment (IBL) + scene.background. */
export function Environment({ hdr, intensity }: { hdr: string | null; intensity: number }) {
  const { gl, scene } = useThree();
  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl); pmrem.compileCubemapShader();
    let target: THREE.WebGLRenderTarget | null = null, cancelled = false;
    const apply = (rt: THREE.WebGLRenderTarget) => { if (cancelled) { rt.dispose(); return; } target = rt; scene.environment = rt.texture; scene.environmentIntensity = intensity; /* the visible sky is DayNight's dome */ };
    const procedural = () => {
      const sky = new Sky(); sky.scale.setScalar(10000);
      const u = sky.material.uniforms; u.turbidity.value = 3.2; u.rayleigh.value = 1.35; u.mieCoefficient.value = .0035; u.mieDirectionalG.value = .82; u.sunPosition.value.copy(SUN_DIR);
      const skyScene = new THREE.Scene(); skyScene.add(sky); apply(pmrem.fromScene(skyScene, 0, .1, 3000)); sky.material.dispose(); sky.geometry.dispose();
    };
    if (hdr) {
      new RGBELoader().loadAsync((import.meta.env.BASE_URL ?? '/') + hdr.replace(/^\//, '')).then(tex => { tex.mapping = THREE.EquirectangularReflectionMapping; apply(pmrem.fromEquirectangular(tex)); tex.dispose(); }).catch(() => procedural());
    } else procedural();
    return () => { cancelled = true; target?.dispose(); pmrem.dispose(); scene.environment = null; scene.background = null; };
  }, [gl, scene, hdr, intensity]);
  return null;
}

/** Key light with a shadow frustum that tightens when the camera is close (sharp near, cheap far). */
export function Sun({ span, controls }: { span: number; controls: React.RefObject<{ target: THREE.Vector3 } | null> }) {
  const light = useRef<THREE.DirectionalLight>(null);
  const snap = useMemo(() => new THREE.Vector3(), []), dir = useMemo(() => new THREE.Vector3(), []), warm = useMemo(() => new THREE.Color(), []);
  const skyDay = useMemo(() => new THREE.Color('#bcd7ee'), []), groundDay = useMemo(() => new THREE.Color('#7d6a4a'), []);
  const hemi = useRef<THREE.HemisphereLight>(null), amb = useRef<THREE.AmbientLight>(null);
  const { scene } = useThree();
  useEffect(() => { const l = light.current; if (!l) return; scene.add(l.target); return () => { scene.remove(l.target); }; }, [scene]);
  useFrame(({ camera }) => {
    const l = light.current, c = controls.current; if (!l || !c) return;
    const dist = camera.position.distanceTo(c.target);
    const half = THREE.MathUtils.clamp(dist * 1.1, 9, span * .95);
    const cam = l.shadow.camera;
    if (Math.abs(cam.right - half) > .5) { cam.left = -half; cam.right = half; cam.top = half; cam.bottom = -half; cam.updateProjectionMatrix(); }
    const texel = (half * 2) / l.shadow.mapSize.x; // snap to texels: no shimmering while panning
    snap.set(Math.round(c.target.x / texel) * texel, Math.round(c.target.y / texel) * texel, Math.round(c.target.z / texel) * texel);
    l.target.position.copy(snap);
    // sun by day, moon by night: blend the two directions through dusk and never let the light go below the horizon
    dir.copy(sky.sunDir).multiplyScalar(sky.day).addScaledVector(sky.moonDir, 1 - sky.day); if (dir.y < .18) dir.y = .18; dir.normalize();
    l.position.copy(snap).addScaledVector(dir, 90); l.target.updateMatrixWorld();
    l.color.set('#9db8ff').lerp(warm.set(sky.twilight > .25 ? '#ffb27a' : '#fff0d6'), sky.day);
    l.intensity = .85 + 1.5 * sky.day;
    const h = hemi.current; if (h) { h.intensity = .6 - .45 * sky.day; h.color.set('#5f7fc0').lerp(skyDay, sky.day); h.groundColor.set('#2a3556').lerp(groundDay, sky.day); }
    const a = amb.current; if (a) a.intensity = .3 * sky.night;
  });
  return <>
    <directionalLight ref={light} intensity={2.3} color="#fff0d6" castShadow shadow-mapSize={[2048, 2048]} shadow-camera-near={1} shadow-camera-far={220} shadow-bias={-.0002} shadow-normalBias={.04} shadow-radius={3} shadow-blurSamples={12} />
    <hemisphereLight ref={hemi} color="#bcd7ee" groundColor="#7d6a4a" intensity={.15} />
    <ambientLight ref={amb} color="#6d86c4" intensity={0} />
  </>;
}

/** Open ocean to the horizon with depth-tinted shallows, foam, fresnel sky reflection and sun glint. */
export function Ocean({ heights, origin, size, sea }: { heights: Float32Array; origin: THREE.Vector2; size: THREE.Vector2; sea: number }) {
  const res = Math.round(Math.sqrt(heights.length * size.x / size.y));
  const { texture, uniforms } = useMemo(() => {
    const data = new Uint8Array(heights.length * 4);
    heights.forEach((y, i) => { data[i * 4] = Math.round(THREE.MathUtils.clamp((y + 2.5) / 7, 0, 1) * 255); data[i * 4 + 3] = 255; });
    const t = new THREE.DataTexture(data, res, heights.length / res, THREE.RGBAFormat); t.magFilter = t.minFilter = THREE.LinearFilter; t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping; t.needsUpdate = true;
    // UniformsUtils.merge clones textures (the clone would be blank) – assign the real one afterwards
    const u = THREE.UniformsUtils.merge([THREE.UniformsLib.fog, { time: { value: 0 }, elev: { value: null }, origin: { value: origin }, size: { value: size }, sea: { value: sea }, sunDir: { value: SUN_DIR.clone() }, dayAmt: { value: 1 } }]);
    u.elev.value = t; return { texture: t, uniforms: u };
  }, [heights, res, origin, size, sea]);
  useEffect(() => () => texture.dispose(), [texture]);
  const mat = useRef<THREE.ShaderMaterial>(null);
  useFrame((_, dt) => { const m = mat.current; if (!m) return; m.uniforms.time.value += dt; m.uniforms.dayAmt.value = sky.day; (m.uniforms.sunDir.value as THREE.Vector3).copy(sky.day > .3 ? sky.sunDir : sky.moonDir); });
  return <mesh position={[0, sea, 0]} rotation={[-Math.PI / 2, 0, 0]} renderOrder={1}>
    <planeGeometry args={[4000, 4000]} />
    <shaderMaterial ref={mat} uniforms={uniforms} fog transparent depthWrite={false} vertexShader={`
      varying vec3 vWorld;
      #include <fog_pars_vertex>
      void main(){
        vec4 w = modelMatrix * vec4(position,1.); vWorld = w.xyz; vec4 mvPosition = viewMatrix * w; gl_Position = projectionMatrix * mvPosition;
        #include <fog_vertex>
      }`}
    fragmentShader={`
      uniform sampler2D elev; uniform vec2 origin; uniform vec2 size; uniform float sea; uniform float time; uniform vec3 sunDir; uniform float dayAmt;
      varying vec3 vWorld;
      #include <fog_pars_fragment>
      float wave(vec2 p, vec2 d, float f, float s, out vec2 g){ float ph = dot(p,d)*f + time*s; g = d*f*cos(ph); return sin(ph); }
      void main(){
        vec2 g1,g2,g3,g4,g; float h = 0.;
        h += .5*wave(vWorld.xz, normalize(vec2(1.,.4)), .9, .9, g1); h += .35*wave(vWorld.xz, normalize(vec2(-.5,1.)), 1.7, 1.3, g2);
        h += .2*wave(vWorld.xz, normalize(vec2(.3,-1.)), 3.1, 1.9, g3); h += .1*wave(vWorld.xz, normalize(vec2(-1.,-.2)), 6.3, 2.6, g4);
        g = .5*g1 + .35*g2 + .2*g3 + .1*g4;
        vec3 N = normalize(vec3(-g.x*.05, 1., -g.y*.05));
        vec3 V = normalize(cameraPosition - vWorld);
        vec2 uv = (vWorld.xz - origin) / size; float ground = texture2D(elev, uv).r*7.-2.5;
        if (uv.x<0.||uv.x>1.||uv.y<0.||uv.y>1.) ground = -3.;
        float sd = sea - ground; if (sd < -.03) discard; float depth = max(sd, 0.);
        vec3 shallow = vec3(.10,.42,.44), deep = vec3(.015,.10,.17);
        vec3 col = mix(shallow, deep, smoothstep(.0, 1.7, depth));
        float fres = .03 + .97*pow(clamp(1. - dot(N,V), 0., 1.), 5.);
        vec3 R = reflect(-V,N); float up = clamp(R.y,0.,1.);
        vec3 sky = mix(vec3(.70,.80,.86), vec3(.22,.42,.72), pow(max(up,1e-4),.55));
        col = mix(col, sky, fres);
        float spec = pow(max(dot(R, normalize(sunDir)),0.), 420.) * 1.4; col += spec * vec3(1.,.93,.78);
        float noise = .5 + .5*sin(vWorld.x*3.1 + time*.9)*sin(vWorld.z*2.7 - time*.7);
        float foam = (1. - smoothstep(.0, .20 + .07*noise, sd)) * (.55 + .45*noise) * smoothstep(-.03, .0, sd);
        col = mix(col, vec3(.92,.96,.94), foam*.85);
        float alpha = mix(.0, 1., smoothstep(.0, .09, depth)) * (.72 + .28*smoothstep(.0,1.,depth));
        alpha = max(alpha, foam*.85);
        col *= mix(vec3(.10,.15,.28), vec3(1.), dayAmt);
        col = clamp(col, 0., 1.); if (col.r != col.r || col.g != col.g || col.b != col.b) col = vec3(.1,.3,.4);
        if (alpha != alpha) alpha = 1.;
        gl_FragColor = vec4(col, alpha);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
        #include <fog_fragment>
      }`} />
  </mesh>;
}
