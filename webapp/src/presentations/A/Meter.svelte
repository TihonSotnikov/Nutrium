<script lang="ts">
    export let value: number;
    export let target: number;
    $: fraction = target > 0 ? Math.max(0, Math.min(1, value / target)) : 0;
</script>

<div class="meter" class:over-target={value > target} aria-hidden="true">
    <span style:transform={'scaleX(' + fraction + ')'}></span>
</div>
