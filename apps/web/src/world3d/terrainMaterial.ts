import * as THREE from 'three';
import { terrainArrays } from './proceduralTextures';
import { SEA } from './heightField';

/** MeshStandardMaterial (so it is lit by the PMREM environment + shadow maps like everything else)
 * extended with a 6-layer biome splat sampled from two texture arrays (albedo+roughness, normal). */
export function createTerrainMaterial() {
  const { albedo, normal } = terrainArrays(256);
  const material = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1, metalness: 0 });
  const uniforms = { uAlb: { value: albedo }, uNrm: { value: normal }, uSea: { value: SEA }, uBump: { value: .62 } };
  material.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>
        attribute vec4 splatA; attribute vec2 splatB;
        varying vec4 vSplatA; varying vec2 vSplatB; varying vec3 vTPos; varying vec3 vTNormal;`)
      .replace('#include <begin_vertex>', `#include <begin_vertex>
        vSplatA = splatA; vSplatB = splatB; vTPos = position; vTNormal = normal;`);
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>
        uniform sampler2DArray uAlb; uniform sampler2DArray uNrm; uniform float uSea; uniform float uBump;
        varying vec4 vSplatA; varying vec2 vSplatB; varying vec3 vTPos; varying vec3 vTNormal;
        float gRough = .9; vec2 gNorm = vec2(0.);
        vec3 rockTri(vec3 p, vec3 n, float layer) {
          vec3 w = pow(abs(n), vec3(4.)); w /= (w.x + w.y + w.z + 1e-4);
          vec3 a = texture(uAlb, vec3(p.xz * .38, layer)).rgb, b = texture(uAlb, vec3(p.xy * .38, layer)).rgb, c = texture(uAlb, vec3(p.zy * .38, layer)).rgb;
          return a * w.y + b * w.z + c * w.x;
        }`)
      .replace('#include <map_fragment>', `
        {
          float w[6]; w[0]=vSplatA.x; w[1]=vSplatA.y; w[2]=vSplatA.z; w[3]=vSplatA.w; w[4]=vSplatB.x; w[5]=vSplatB.y;
          vec2 uvA = vTPos.xz * .38, uvB = vTPos.xz * .071 + vec2(.37,.11), uvC = mat2(.8,.6,-.6,.8) * vTPos.xz * .131;
          vec3 nT = normalize(vTNormal);
          vec4 alb = vec4(0.); vec2 nxy = vec2(0.);
          for (int i = 0; i < 6; i++) {
            float wi = w[i]; if (wi < .004) continue;
            float L = float(i);
            vec4 a = texture(uAlb, vec3(uvA, L));
            if (i == 3) a.rgb = rockTri(vTPos, nT, L);
            float mb = dot(texture(uAlb, vec3(uvB, L)).rgb, vec3(.333)), mc = dot(texture(uAlb, vec3(uvC, L)).rgb, vec3(.333));
            a.rgb *= mix(1., clamp(mb / max(mc, .01), .7, 1.4), .55);       // macro variation hides the tile repeat
            vec3 n1 = texture(uNrm, vec3(uvA, L)).xyz * 2. - 1., n2 = texture(uNrm, vec3(uvB * 2.7, L)).xyz * 2. - 1.;
            alb += a * wi; nxy += (n1.xy + n2.xy * .6) * wi;
          }
          float wet = 1. - smoothstep(.0, .2, abs(vTPos.y - uSea - .02));        // damp shoreline: darker, glossier
          alb.rgb *= 1. - wet * .32; gRough = alb.a * (1. - wet * .4); gNorm = nxy;
          diffuseColor.rgb *= alb.rgb * 1.08;
        }`)
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor = clamp(gRough, .05, 1.);')
      .replace('#include <normal_fragment_maps>', `
        { vec3 wn = normalize(normalize(vTNormal) + vec3(gNorm.x, 0., gNorm.y) * uBump);
          normal = normalize((viewMatrix * vec4(wn, 0.)).xyz); }`);
  };
  material.customProgramCacheKey = () => 'synapse-terrain-splat-v1';
  return { material, dispose() { albedo.dispose(); normal.dispose(); material.dispose(); } };
}
