function publicAttachments(value) {
  if (!Array.isArray(value)) return [];
  const seen = new Set();
  return value.filter((item) => {
    if (!item || typeof item !== 'object' || typeof item.id !== 'string' ||
        !/^[A-Za-z0-9_-]{1,80}$/.test(item.id) || seen.has(item.id) ||
        typeof item.name !== 'string' || !item.name.trim() || item.name.length > 200 ||
        !['image/png', 'application/pdf'].includes(item.mediaType) ||
        !Number.isSafeInteger(item.size) || item.size < 1 || item.size > 2097152 ||
        item.contentPath !== `/api/v1/attachments/${item.id}/content`) return false;
    seen.add(item.id);
    return true;
  });
}

module.exports = { publicAttachments };
