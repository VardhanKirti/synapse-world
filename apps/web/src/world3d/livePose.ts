import * as THREE from 'three';

/** Per-frame smoothed citizen poses, written by CitizenLayer and read by the camera rig / minimap.
 * Kept outside React state: it changes every frame and must never trigger a re-render. */
export interface Pose { pos: THREE.Vector3; heading: number; speed: number; trail: THREE.Vector3[]; lastCell: number }
export const livePose = new Map<number, Pose>();

/** meshes the follow camera must not pass through (buildings) */
export const occluders = new Set<THREE.Object3D>();
