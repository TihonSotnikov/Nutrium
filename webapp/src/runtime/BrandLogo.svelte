<script lang="ts">
    import logo from './brand-logo.svg';
    export let size = 64;
</script>

<!-- The adjacent product name or screen heading provides the accessible label. -->
<img src={logo} alt="" width={size} height={size} data-nutrium-logo draggable="false"/>

<style>
    img {
        display: block;
        flex: none;
        object-fit: contain;
    }
</style>
