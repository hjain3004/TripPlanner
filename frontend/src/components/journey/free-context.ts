/**
 * Frees a canvas's graphics memory just after its page has gone. Freed in the same moment, the empty canvas could be
 * painted once more, and that white frame stayed up while the next page was being built.
 */
export function freeContext(gl: WebGL2RenderingContext | WebGLRenderingContext): void {
  setTimeout(() => gl.getExtension("WEBGL_lose_context")?.loseContext(), 1000);
}
