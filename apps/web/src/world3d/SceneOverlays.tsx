import { useFrame } from '@react-three/fiber';
import { useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import type { CitizenDTO, ReportDTO, SettlementDTO, TileMapDTO } from '../types';
import { SEA, clamp, type HeightField } from './heightField';
import { useWorldStore } from '../store';

export function ResourceMarkers({map,field}:{map:TileMapDTO;field:HeightField}){
  const markers=useMemo(()=>map.stock.flatMap((stock,index)=>stock>0&&map.capacity[index]>0&&index%3===0?[{p:field.cellPosition(index),ratio:stock/map.capacity[index],type:map.terrain[index]}]:[]),[map,field]);
  const ref=useRef<THREE.InstancedMesh>(null);
  useEffect(()=>{const dummy=new THREE.Object3D();markers.forEach(({p,ratio,type},index)=>{dummy.position.copy(p);dummy.position.y=Math.max(SEA,p.y)+.11;dummy.rotation.set(-Math.PI/2,0,0);dummy.scale.set(.22+ratio*.17,.22+ratio*.17,1);dummy.updateMatrix();ref.current?.setMatrixAt(index,dummy.matrix);ref.current?.setColorAt(index,new THREE.Color(type===0?'#83c6d9':type===2?'#9bc287':'#f0d080'))});if(ref.current){ref.current.instanceMatrix.needsUpdate=true;if(ref.current.instanceColor)ref.current.instanceColor.needsUpdate=true}},[markers]);
  return <instancedMesh ref={ref} args={[undefined,undefined,markers.length]}><ringGeometry args={[.7,1,14]}/><meshBasicMaterial transparent opacity={.66} side={THREE.DoubleSide} toneMapped={false}/></instancedMesh>;
}

export function LabelProjection({field,settlements,labels}:{field:HeightField;settlements:SettlementDTO[];labels:React.RefObject<Map<number,HTMLDivElement>>}){
  const projected=useMemo(()=>new THREE.Vector3(),[]);
  useFrame(({camera,size})=>{for(const s of settlements){const element=labels.current.get(s.id);if(!element)continue;const world=field.cellPosition(s.pos);world.y+=3.2;projected.copy(world).project(camera);const x=(projected.x*.5+.5)*size.width,y=(-projected.y*.5+.5)*size.height;element.style.transform=`translate3d(${x}px,${y}px,0) translate(-50%,-100%)`;element.style.opacity=String(clamp(1.25-camera.position.distanceTo(world)/220,.48,1));element.style.visibility=projected.z>=-1&&projected.z<=1&&Math.abs(projected.x)<1.05&&Math.abs(projected.y)<1.05?'visible':'hidden';}});
  return null;
}

export function CivicHeatmap({ field, layer, historicalCitizens, historicalReports }: {
  field: HeightField; layer: string; historicalCitizens?: CitizenDTO[]; historicalReports?: ReportDTO[];
}) {
  const live = useWorldStore(s => s.citizens);
  const reports = useWorldStore(s => s.reports);
  const points = useMemo(() => {
    const totals = new Map<number, {sum:number; count:number}>();
    const add = (pos:number, value:number) => {
      const item = totals.get(pos) ?? {sum:0,count:0}; item.sum += value; item.count++; totals.set(pos,item);
    };
    if (layer === "crime") {
      for (const report of historicalReports ?? reports) add(report.pos, 1);
    } else {
      for (const c of historicalCitizens ?? Object.values(live)) {
        if (!c.alive) continue;
        const value = layer === "wealth" ? c.credits + Number(c.savings ?? c.life?.savings ?? 0)
          : layer === "happiness" ? 1000 - Number(c.stress ?? c.life?.stress ?? 0) : 1;
        add(c.pos, value);
      }
    }
    return [...totals].map(([pos,item]) => ({pos, value: layer === "wealth" || layer === "happiness" ? item.sum/item.count : item.sum}));
  }, [layer, live, reports, historicalCitizens, historicalReports]);
  const max = Math.max(1, ...points.map(p=>p.value));
  return <group>{points.map(({pos,value}) => {
    const p = field.cellPosition(pos);
    const intensity = value / max;
    const color = new THREE.Color("#235d91").lerp(new THREE.Color("#f98e3b"),intensity);
    return <mesh key={pos} position={[p.x,Math.max(SEA,p.y)+.16,p.z]} rotation={[-Math.PI/2,0,0]}>
      <circleGeometry args={[.7+intensity*1.1,16]}/><meshBasicMaterial color={color} transparent opacity={.25+intensity*.55} depthWrite={false}/>
    </mesh>;
  })}</group>;
}
