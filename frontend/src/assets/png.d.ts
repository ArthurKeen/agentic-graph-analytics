// next-env.d.ts declares this too, but it is generated and not committed.
declare module "*.png" {
  const image: { src: string; width: number; height: number };
  export default image;
}
