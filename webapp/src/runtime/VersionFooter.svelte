<script lang="ts">
    const version = import.meta.env.VITE_NUTRIUM_VERSION;
</script>

<small class="version-footer">Nutrium {version && version !== 'unversioned' ? version : '· версия разработки'}</small>

<style>
    .version-footer { display: block; text-align: center; padding: 8px 0; color: var(--muted, currentColor); }
</style>
