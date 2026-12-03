import { api } from '../api'

export function useCollectionActions({ getUserId, getItems, getNodes, notify }) {
  const pending = new Set()

  async function toggleCollect(item, collected = !item.is_collected) {
    const userId = getUserId()
    const key = `${userId}:${item.event_id}`
    if (pending.has(key)) return false
    pending.add(key)

    try {
      const response = collected
        ? await api.addCollection({ user_id: userId, event_id: item.event_id })
        : await api.removeCollection(item.event_id, { user_id: userId })

      if (!['in_collection', 'removed'].includes(response.status)) {
        throw new Error('Failed to update collection status')
      }

      const isCollected = response.status === 'in_collection'
      for (const copy of [item, ...getItems(), ...getNodes()]) {
        if (String(copy.event_id) === String(item.event_id)) {
          copy.is_collected = isCollected
        }
      }
      notify(
        isCollected ? 'Saved to Collections!' : 'Removed from Collections',
        isCollected ? 'success' : 'info'
      )
      return true
    } catch (err) {
      notify(err.message || 'Failed to update collection', 'error')
      return false
    } finally {
      pending.delete(key)
    }
  }

  return { toggleCollect }
}
