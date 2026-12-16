<!-- 403页面（M15a.3 文案对齐现网 ForbiddenPage：标题/副文/按钮逐字） -->
<template>
  <FaException
    :data="{
      code: '403',
      title: $t('exceptionPage.403'),
      desc: $t('exceptionPage.403Desc'),
      btnText: $t('exceptionPage.gohome'),
      imgUrl,
    }"
    :show-back="false"
  />
</template>

<script setup lang="ts">
import imgUrl from "@imgs/svg/403.svg";
defineOptions({ name: "Exception403" });
</script>
