import Renderer from './Renderer.svelte';
import type {RendererDefinition} from '../../runtime/appearance';
import {motion} from './motion';

export default {
    component: Renderer,
    chrome: {header:'#f0f2f8', background:'#f0f2f8', bottomBar:'#ffffff'},
    motion,
} satisfies RendererDefinition;
