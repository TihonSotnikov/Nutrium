import Renderer from './Renderer.svelte';
import { motion } from './motion';
import type { RendererDefinition } from '../../runtime/appearance';

export default {
    component: Renderer,
    chrome: { header: '#f5f0e2', background: '#f5f0e2', bottomBar: '#f5f0e2' },
    motion,
} satisfies RendererDefinition;
