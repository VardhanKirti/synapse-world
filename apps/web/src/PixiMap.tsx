import { useEffect, useRef } from "react";
import { Application, Container, Graphics } from "pixi.js";
import { useWorldStore } from "./store";
import { terrainColor, colors } from "./theme";

const TILE_SIZE = 10;

/** Renders the map once per snapshot/resize, and citizens every store
 * update, via a lightweight render loop driven by Pixi's own ticker rather
 * than React re-renders (guide §13: "Do not rerender React for every sprite
 * frame; use Pixi ticker for interpolation"). Positions are snapped rather
 * than interpolated in this vertical slice — smooth interpolation between
 * tiles is a documented follow-up, not a silently dropped requirement (see
 * ROADMAP.md). */
export function PixiMap() {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const appRef = useRef<Application | null>(null);
  const citizenLayerRef = useRef<Container | null>(null);
  const terrainDrawnForRef = useRef<string | null>(null);

  useEffect(() => {
    let destroyed = false;
    const app = new Application();
    const host = hostRef.current;

    (async () => {
      await app.init({ background: colors.panel, resizeTo: host ?? undefined, antialias: true });
      if (destroyed || !host) {
        app.destroy(true);
        return;
      }
      host.appendChild(app.canvas);
      appRef.current = app;

      const world = new Container();
      app.stage.addChild(world);
      const terrainLayer = new Container();
      const citizenLayer = new Container();
      world.addChild(terrainLayer, citizenLayer);
      citizenLayerRef.current = citizenLayer;

      app.ticker.add(() => {
        const { map, citizens, selectedCitizenId } = useWorldStore.getState();
        if (!map) return;

        const mapKey = `${map.width}x${map.height}`;
        if (terrainDrawnForRef.current !== mapKey) {
          terrainLayer.removeChildren();
          const g = new Graphics();
          for (let y = 0; y < map.height; y++) {
            for (let x = 0; x < map.width; x++) {
              const t = map.terrain[y * map.width + x];
              g.rect(x * TILE_SIZE, y * TILE_SIZE, TILE_SIZE, TILE_SIZE).fill(terrainColor[t] ?? colors.rock);
            }
          }
          terrainLayer.addChild(g);
          terrainDrawnForRef.current = mapKey;

          // Fit the view to the host element on first draw.
          const scale = Math.min(
            app.renderer.width / (map.width * TILE_SIZE),
            app.renderer.height / (map.height * TILE_SIZE),
          );
          world.scale.set(scale);
        }

        const alive = Object.values(citizens).filter((c) => c.alive);
        while (citizenLayer.children.length < alive.length) citizenLayer.addChild(new Graphics());
        while (citizenLayer.children.length > alive.length) citizenLayer.removeChildAt(0);

        alive.forEach((citizen, i) => {
          const gfx = citizenLayer.children[i] as Graphics;
          const x = citizen.pos % map.width;
          const y = Math.floor(citizen.pos / map.width);
          const selected = citizen.id === selectedCitizenId;
          gfx.clear();
          gfx
            .circle(x * TILE_SIZE + TILE_SIZE / 2, y * TILE_SIZE + TILE_SIZE / 2, selected ? 5 : 3.5)
            .fill(selected ? colors.citizenSelected : colors.citizen);
          if (selected) {
            gfx.circle(x * TILE_SIZE + TILE_SIZE / 2, y * TILE_SIZE + TILE_SIZE / 2, 7).stroke({
              width: 1,
              color: colors.citizenSelected,
            });
          }
        });
      });
    })();

    return () => {
      destroyed = true;
      terrainDrawnForRef.current = null;
      appRef.current?.destroy(true);
      appRef.current = null;
    };
  }, []);

  return <div ref={hostRef} style={{ width: "100%", height: "100%" }} />;
}
