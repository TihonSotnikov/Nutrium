<script lang="ts">
    import AboutContent from '../../runtime/AboutContent.svelte';
    export let personal=false;
    export let weight=true;
</script>

<AboutContent {personal} {weight}/>
