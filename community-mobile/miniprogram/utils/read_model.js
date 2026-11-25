/** 把网站公开 JSON 收成小程序页面状态。不依赖 wx。 */

function homeView(payload, message, forced) {
  if (forced === "loading") {
    return { news: [], topics: [], newsState: "loading", topicsState: "loading", message: "" };
  }
  if (!payload) {
    return {
      news: [],
      topics: [],
      newsState: "error",
      topicsState: "error",
      message: message || "新闻和热帖暂时不能读取。"
    };
  }
  const news = payload.news || [];
  const topics = payload.topTopics || [];
  const topicsDown = payload.topicsState === "unavailable";
  return {
    news,
    topics: topicsDown ? [] : topics,
    newsState: news.length ? "ok" : "empty",
    topicsState: topicsDown ? "error" : topics.length ? "ok" : "empty",
    message: topicsDown ? "热帖暂时不能核对。" : ""
  };
}

function discussionView(payload, message) {
  if (!payload) {
    return {
      title: "",
      posts: [],
      targetState: "error",
      targetPostNumber: null,
      problemUid: "",
      message: message || "这个讨论暂时不能读取。",
      longFormula: false
    };
  }
  const posts = (payload.posts || []).map((post) => {
    const source = String(post.sourceMarkdown || "");
    return {
      ...post,
      excerpt: source.slice(0, 40),
      longFormula: /pmatrix|\\begin\{/.test(source),
      contentBlocks: contentBlocks(source)
    };
  });
  return {
    title: payload.topic && payload.topic.title ? payload.topic.title : "",
    posts,
    targetState: payload.targetState || "visible",
    targetPostNumber: payload.targetPostNumber,
    problemUid: (payload.problemUids || [])[0] || "",
    message: payload.targetState === "missing" ? "没有这一楼。" : payload.targetState === "withdrawn" ? "这一楼已经撤下。" : "",
    longFormula: posts.some((post) => post.longFormula)
  };
}

function contentBlocks(source) {
  return String(source).split(/(\$\$[\s\S]*?\$\$|```[\s\S]*?```)/g)
    .filter(Boolean)
    .map((text) => {
      if (text.startsWith("$$") && text.endsWith("$$")) {
        return { type: "formula", text: text.slice(2, -2) };
      }
      if (text.startsWith("```") && text.endsWith("```")) {
        return { type: "code", text: text.slice(3, -3) };
      }
      return { type: "text", text };
    });
}

function sourceView(payload, message) {
  if (!payload) {
    return { source: null, state: "error", message: message || "这个来源暂时不能读取。" };
  }
  return { source: payload, state: "ok", message: "" };
}

function problemView(payload, message) {
  if (!payload) {
    return { item: null, message: message || "没有这个公开问题。", sourceId: "", floorTopic: null, floorPost: null };
  }
  const source = (payload.sources || [])[0] || null;
  const floor = (payload.discussions || [])[0] || null;
  return {
    item: payload,
    message: "",
    sourceId: source ? source.id : "",
    floorTopic: floor ? floor.topicId : null,
    floorPost: floor ? floor.postNumber : null
  };
}

function searchView(payload, query, message) {
  const text = String(query || "").trim();
  if (message) return { items: [], query: text, state: "error", message };
  if (!text) return { items: [], query: "", state: "empty", message: "请输入要查找的内容。" };
  const items = payload && payload.items ? payload.items : [];
  return { items, query: text, state: items.length ? "ok" : "empty", message: items.length ? "" : "没有找到公开内容。" };
}

function newsDetailView(item, message) {
  if (!item) {
    return { missing: true, item: null, problemUid: "", floorTopic: null, floorPost: null, message: message || "这篇内容已经撤下或不存在。" };
  }
  const discussion = item.discussion || null;
  return {
    missing: false,
    item,
    problemUid: (item.problemUids && item.problemUids[0]) || "",
    floorTopic: discussion ? discussion.topicId : null,
    floorPost: discussion ? discussion.postNumber : null,
    message: ""
  };
}

module.exports = { homeView, discussionView, problemView, searchView, newsDetailView, sourceView };
