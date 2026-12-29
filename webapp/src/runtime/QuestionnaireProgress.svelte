<script lang="ts">
    import type {RendererRuntime} from './contract';
    import {questionnaireSteps} from './profile-flow';

    export let runtime: RendererRuntime;
    const {screen, step, profile, boot, editProfile, ageSetup, reviewEdit, preferenceReview} = runtime.state;
    $: steps = questionnaireSteps($profile, !$boot?.profile);
    $: current = steps.indexOf($step) + 1;
</script>

{#if ($screen==='onboarding' || $screen==='profile') && (!$editProfile || $ageSetup) && !$reviewEdit && !$preferenceReview && current}
    <div class="progress onboarding-progress" role="progressbar" aria-label="Заполнение анкеты"
         aria-valuemin="1" aria-valuemax={steps.length} aria-valuenow={current} aria-valuetext={'Шаг '+current+' из '+steps.length}>
        <span style:width={current/steps.length*100+'%'}></span>
    </div>
{/if}
