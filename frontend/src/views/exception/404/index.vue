<!-- 404页面（M15a.3 文案对齐现网 NotFoundPage：标题/副文含动态路径/按钮逐字） -->
<template>
  <FaException
    :data="{
      code: '404',
      title: $t('exceptionPage.404'),
      desc: $t('exceptionPage.404Desc', { path: currentPath }),
      btnText: $t('exceptionPage.gohome'),
      imgUrl,
    }"
    :show-back="false"
  />
</template>

<script setup lang="ts">
import imgUrl from "@imgs/svg/404.svg";
defineOptions({ name: "Exception404" });

// 现网口径：副文动态显示当前路径（「路径 {pathname} 不存在或尚未开放」）
const route = useRoute();
const currentPath = computed(() => route.path);
</script>
