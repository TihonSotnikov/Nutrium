<script lang="ts">
    export let title = '';
</script>

<section class="settings-group">
    {#if title}<h2 class="settings-group-title">{title}</h2>{/if}
    <div class="panel settings-panel"><slot /></div>
</section>
