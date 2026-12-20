/** Visual language per guide §13: warm off-white panels, deep slate text,
 * muted teal water, ochre resources, red only for danger. No gradients. */

export const colors = {
  panel: 0xf6f3ec,
  panelBorder: 0xd8d2c2,
  ink: 0x2b2f36,
  inkMuted: 0x6b7280,
  water: 0x3f7d7a,
  grass: 0x9fae7e,
  forest: 0x5f7a4e,
  rock: 0x8a8378,
  fertile: 0xc7983f,
  citizen: 0x2b2f36,
  citizenSelected: 0x1b4332,
  danger: 0xb3432b,
} as const;

export const terrainColor: Record<number, number> = {
  0: colors.water,
  1: colors.grass,
  2: colors.forest,
  3: colors.rock,
  4: colors.fertile,
};
