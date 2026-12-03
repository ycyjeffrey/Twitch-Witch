import { computed, onBeforeUnmount, ref } from 'vue'

export function useSearchPagination(search, emptyResult, notify) {
  const pageSize = 30
  const data = ref(emptyResult())
  const page = ref(1)
  const loading = ref(false)
  const error = ref('')
  const pageCount = computed(() => Math.max(1, Math.ceil(data.value.total / pageSize)))
  let submittedParams = {}
  let requestId = 0

  async function loadPage(nextPage) {
    const id = ++requestId
    page.value = nextPage
    loading.value = true
    error.value = ''
    data.value = emptyResult()
    try {
      for (const key of ['start_date', 'end_date']) {
        const value = submittedParams[key]
        const date = new Date(`${value}T00:00:00Z`)
        if (value && (!/^\d{4}-\d{2}-\d{2}$/.test(value) ||
          Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== value)) {
          throw new Error('Please enter valid start and end dates.')
        }
      }
      if (submittedParams.start_date && submittedParams.end_date &&
        submittedParams.start_date > submittedParams.end_date) {
        throw new Error('Start date must be on or before end date.')
      }
      const result = await search({
        ...submittedParams,
        limit: pageSize,
        offset: (nextPage - 1) * pageSize,
      })
      if (id === requestId) data.value = result
    } catch (err) {
      if (id !== requestId) return
      error.value = `Search failed: ${err?.message || 'Please try again.'}`
      notify(error.value, 'error')
    } finally {
      if (id === requestId) loading.value = false
    }
  }

  function runSearch(params) {
    submittedParams = { ...params }
    return loadPage(1)
  }

  function changePage(nextPage) {
    if (loading.value || !Number.isInteger(nextPage) || nextPage < 1 || nextPage > pageCount.value) return
    return loadPage(nextPage)
  }

  function retry() {
    return loadPage(page.value)
  }

  onBeforeUnmount(() => { requestId += 1 })

  return { data, page, pageSize, loading, error, runSearch, changePage, retry }
}
