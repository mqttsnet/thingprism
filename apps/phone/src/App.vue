<script setup lang="ts">
import { IonApp, IonRouterOutlet } from '@ionic/vue'
import { watchEffect } from 'vue'

import { useAppearance } from '@/app/appearance'

import { applyTheme } from './theme'

/** The whole phone app: Ionic's navigation stack, in light or dark as chosen in 我的. */
const appearance = useAppearance()
watchEffect(() => applyTheme(appearance.dark))
</script>

<template>
  <IonApp>
    <IonRouterOutlet />
  </IonApp>
</template>
