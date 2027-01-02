import type { Ref } from 'vue';

import { onScopeDispose, ref } from 'vue';

/** 单个概览数据源的独立加载、错误与竞态管理 */
export function useOverviewResource<T>(fetcher: () => Promise<T>) {
  const data: Ref<null | T> = ref(null);
  const loading = ref(false);
  const failed = ref(false);
  let seq = 0;
  let disposed = false;

  onScopeDispose(() => {
    disposed = true;
  });

  async function load() {
    const currentSeq = ++seq;
    loading.value = true;
    failed.value = false;
    try {
      const result = await fetcher();
      if (disposed || currentSeq !== seq) return;
      data.value = result;
    } catch {
      if (disposed || currentSeq !== seq) return;
      failed.value = true;
    } finally {
      if (!disposed && currentSeq === seq) {
        loading.value = false;
      }
    }
  }

  return { data, failed, load, loading };
}
