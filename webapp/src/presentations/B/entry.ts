import Renderer from './Renderer.svelte';
import type {RendererDefinition} from '../../runtime/appearance';
import {ledgerMotion} from './motion';

export default {
    component: Renderer,
    chrome: {header:'#f3f1e7', background:'#f3f1e7', bottomBar:'#f3f1e7'},
    motion: ledgerMotion,
} satisfies RendererDefinition;
