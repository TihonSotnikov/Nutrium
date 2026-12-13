import Renderer from './Renderer.svelte';
import type {RendererDefinition} from '../../runtime/appearance';
import {motion} from './motion';

export default {
    component: Renderer,
    chrome: {header: '#f8f6f0', background: '#f8f6f0', bottomBar: '#eee9f2'},
    motion,
} satisfies RendererDefinition;
