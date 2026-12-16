<!-- OpenViking Dashboard 本地登录页（无演示账号、无注册/找回密码、无第三方 OAuth、无 LDAP） -->
<template>
  <div class="login-page-root flex h-screen w-full flex-col overflow-hidden" :style="loginBgStyle">
    <FaLoginCenterBackdrop v-if="panelAlign === 'center'" viewport-fixed />
    <FaAuthTopBar v-model:panel-align="panelAlign" />

    <div
      class="login-auth-split relative z-1 flex min-h-0 flex-1 overflow-hidden"
      :class="`login-auth-split--${panelAlign}`"
    >
      <div
        v-if="panelAlign !== 'center'"
        class="login-auth-split__col login-auth-split__col--illustration"
      >
        <FaLoginLeftView hide-top-branding />
      </div>

      <div
        class="login-auth-split__col login-auth-split__col--form login-page-panel relative flex min-h-0 min-w-0 flex-col"
        :class="panelAlign === 'center' ? 'bg-transparent' : 'bg-(--fa-canvas)'"
      >
        <div
          class="login-page-panel__main relative z-1 flex min-h-0 flex-1 flex-col overflow-hidden px-5 pb-2 pt-14 md:px-10 md:pt-18"
        >
          <ElScrollbar>
            <div
              class="login-page-panel__scroll pb-6"
              :class="panelAlign === 'center' && 'login-page-panel__scroll--centered'"
            >
              <div
                class="login-panel-align-row flex w-full items-center justify-center max-sm:min-h-0"
                :class="
                  panelAlign === 'center'
                    ? 'min-h-0 flex-1 py-4'
                    : 'min-h-[min(720px,calc(100vh-13rem))]'
                "
              >
                <div class="auth-right-wrap">
                  <div class="form">
                    <div class="form-intro">
                      <h3 class="title" data-testid="login-title">{{ panelTitle }}</h3>
                      <p class="sub-title">{{ panelSubTitle }}</p>
                    </div>

                    <FaLoginAccountForm
                      ref="accountFormRef"
                      v-model:is-passing="isPassing"
                      v-model:is-click-pass="isClickPass"
                      v-model:login-form="loginForm"
                      :rules="rules"
                      :captcha-state="captchaState"
                      :code-loading="codeLoading"
                      :form-key="formKey"
                      :loading="loading"
                      @submit="handleSubmit"
                      @get-captcha="getCaptcha"
                      @slider-pass="handleSliderPass"
                      @request-puzzle="handlePuzzleRequest"
                    />
                  </div>
                </div>
              </div>
            </div>
          </ElScrollbar>
        </div>

        <footer
          class="login-page-footer login-page-footer--pinned shrink-0 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3"
          :class="panelAlign === 'center' && 'login-page-footer--floating-layout'"
        >
          <div class="login-footer-text text-sm">
            <div class="login-footer-row">
              <span>{{ brandFooterText }}</span>
            </div>
          </div>
        </footer>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onActivated, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import type { LocationQuery, RouteLocationRaw } from "vue-router";
import { useI18n } from "vue-i18n";
import { ElNotification, ElScrollbar } from "element-plus";
import type { FormRules } from "element-plus";
import AuthAPI, { type CaptchaInfo, type LoginFormData } from "@/api/module_system/auth";
import AppConfig, { isUpstreamOfficialAsset } from "@/config";
import { CHANGE_PASSWORD_PATH } from "@/router/routes";
import { refreshState } from "@/router/refresh";
import { useAppStore, useConfigStore, useSettingsStore, useUserStore } from "@stores";
import { HttpError } from "@utils";
import { useLoginPanelAlign } from "./components/composables/useLoginPanelAlign";
import FaLoginAccountForm from "./components/forms/FaLoginAccountForm.vue";
import FaLoginCenterBackdrop from "./components/backdrops/FaLoginCenterBackdrop.vue";
import FaLoginLeftView from "./components/backdrops/FaLoginLeftView.vue";
import FaAuthTopBar from "./components/widgets/FaAuthTopBar.vue";

defineOptions({ name: "Login" });

const configStore = useConfigStore();
const settingStore = useSettingsStore();
const appStore = useAppStore();
const userStore = useUserStore();
const router = useRouter();
const route = useRoute();
const { t, locale } = useI18n();

const { panelAlign } = useLoginPanelAlign();

const panelTitle = computed(() => t("login.title") || AppConfig.systemInfo.name);
const panelSubTitle = computed(() => t("login.subTitle"));
const brandFooterText = computed(() => AppConfig.systemInfo.name);

const formKey = ref(0);
const isPassing = ref(false);
const isClickPass = ref(false);
const loading = ref(false);
const codeLoading = ref(false);

const accountFormRef = ref<InstanceType<typeof FaLoginAccountForm> | null>(null);

watch(locale, () => {
  formKey.value++;
});

const loginForm = ref<LoginFormData>({
  username: "",
  password: "",
  captcha_key: "",
  remember: true,
  login_type: "PC端",
});

const loginBgStyle = computed(() => {
  const bg = configStore.configData?.login_bg?.config_value?.trim();
  // 上游官方登录背景属于上游品牌资源，不采用（使用内置登录页视觉）
  return bg && !isUpstreamOfficialAsset(bg)
    ? { backgroundImage: `url(${bg})`, backgroundSize: "cover", backgroundPosition: "center" }
    : {};
});

const captchaState = reactive<CaptchaInfo>({
  enable: false,
  key: "",
  img_base: "",
  piece_base: "",
  piece_y: 0,
  piece_width: 55,
  piece_height: 48,
  bg_width: 320,
  bg_height: 160,
});

const rules = computed<FormRules>(() => ({
  username: [
    {
      required: true,
      trigger: "blur",
      message: t("login.message.username.required"),
    },
  ],
  password: [
    {
      required: true,
      trigger: "blur",
      message: t("login.message.password.required"),
    },
  ],
}));

async function getCaptcha() {
  try {
    codeLoading.value = true;
    const response = await AuthAPI.getCaptcha();
    const data = response.data.data;
    loginForm.value.captcha_key = data.key;
    captchaState.img_base = data.img_base ?? "";
    captchaState.piece_base = data.piece_base ?? "";
    captchaState.piece_y = data.piece_y ?? 0;
    captchaState.piece_width = data.piece_width ?? 55;
    captchaState.piece_height = data.piece_height ?? 48;
    captchaState.bg_width = data.bg_width ?? 320;
    captchaState.bg_height = data.bg_height ?? 160;
    captchaState.enable = Boolean(data.enable);
    isPassing.value = false;
    isClickPass.value = false;
  } catch {
    captchaState.enable = false;
    loginForm.value.captcha_key = "";
  } finally {
    codeLoading.value = false;
  }
}

async function handlePuzzleRequest() {
  await getCaptcha();
  accountFormRef.value?.openPuzzle?.();
}

async function handleSliderPass(position: number) {
  if (!loginForm.value.captcha_key) return;
  try {
    await AuthAPI.sliderComplete(loginForm.value.captcha_key, position);
    isPassing.value = true;
  } catch {
    isPassing.value = false;
    accountFormRef.value?.resetDragVerify?.();
    await getCaptcha();
  }
}

function resolveRedirectTarget(query: LocationQuery): RouteLocationRaw {
  const defaultPath = "/";
  const rawRedirect = (query.redirect as string) || defaultPath;
  try {
    const resolved = router.resolve(rawRedirect);
    return {
      path: resolved.path,
      query: resolved.query,
    };
  } catch {
    return { path: defaultPath };
  }
}

onMounted(async () => {
  try {
    await configStore.getConfig(true);
  } catch {
    // 忽略未登录状态下的配置拉取异常
  }
  // OV 身份认证类加载失败（401/403）时守卫已放行本页，此处不得再弹回首页，否则形成循环重定向
  if (userStore.isLogin && !refreshState.ovMeLoadFailed) {
    if (userStore.mustChangePassword) {
      await router.replace({ path: CHANGE_PASSWORD_PATH });
    } else {
      await router.replace(resolveRedirectTarget(route.query));
    }
    return;
  }
  await getCaptcha();
});

onActivated(() => {
  void getCaptcha();
});

watch(
  () => route.fullPath,
  () => {
    if (route.path === "/login") {
      void getCaptcha();
    }
  }
);

const handleSubmit = async () => {
  if (!accountFormRef.value) return;
  // M12 复审遗留（登录回车防重入）：密码框回车会同时命中输入框与表单两条 submit 路径，
  // 加载标记必须在任何 await 之前同步置位，后续重复触发一律忽略，保证不并发提交
  if (loading.value) return;
  loading.value = true;

  try {
    // ElForm 的 validate() 在校验失败且未传回调时会以 invalidFields reject：
    // 这里吞掉 reject 走「校验未通过」提前返回，不能落入外层 catch ——
    // 否则 formKey++ 会重挂表单清掉刚显示的字段错误、多发一次验证码请求，
    // 且 catch 里的兜底通知会把 invalidFields 对象渲染成 [object Object]
    const valid = await accountFormRef.value.validate?.()?.catch(() => false);
    if (!valid) return;

    if (captchaState.enable && !isPassing.value) {
      isClickPass.value = true;
      return;
    }

    await userStore.login(loginForm.value);

    if (userStore.mustChangePassword) {
      await router.replace({ path: CHANGE_PASSWORD_PATH });
      return;
    }

    await router.replace(resolveRedirectTarget(route.query));

    if (settingStore.showGuide) {
      appStore.showGuide(true);
    }
  } catch (error) {
    formKey.value++;
    await getCaptcha();
    if (!(error instanceof HttpError)) {
      console.error("[Login] Unexpected error:", error);
      ElNotification({
        title: "提示",
        message: error instanceof Error ? error.message : String(error),
        type: "error",
      });
    }
  } finally {
    loading.value = false;
  }
};
</script>
