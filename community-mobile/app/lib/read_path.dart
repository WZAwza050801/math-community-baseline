import 'package:community_app/catalog.dart';
import 'package:community_app/community_api.dart';
import 'package:material_ui/material_ui.dart';

class CommunityApp extends StatelessWidget {
  const CommunityApp({super.key, required this.bundle, this.api});

  final DemoBundle bundle;
  final CommunityApi? api;

  @override
  Widget build(BuildContext context) {
    return CommunityScope(
      bundle: bundle,
      api: api,
      child: MaterialApp(
        title: '数学社区',
        theme: ThemeData(
          colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF2AA8C4)),
        ),
        home: HomeShell(bundle: bundle, api: api),
      ),
    );
  }
}

class CommunityScope extends InheritedWidget {
  const CommunityScope({
    super.key,
    required this.bundle,
    required this.api,
    required super.child,
  });

  final DemoBundle bundle;
  final CommunityApi? api;

  static CommunityScope of(BuildContext context) {
    return context.dependOnInheritedWidgetOfExactType<CommunityScope>()!;
  }

  @override
  bool updateShouldNotify(CommunityScope oldWidget) => api != oldWidget.api;
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key, required this.bundle, this.api});

  final DemoBundle bundle;
  final CommunityApi? api;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int index = 0;

  @override
  Widget build(BuildContext context) {
    final pages = [
      NewsTab(bundle: widget.bundle, api: widget.api),
      CommunityTab(bundle: widget.bundle, api: widget.api),
      ProblemTab(bundle: widget.bundle, api: widget.api),
      AccountTab(api: widget.api),
    ];
    return Scaffold(
      appBar: AppBar(
        title: const Text('数学社区'),
        actions: [
          IconButton(
            key: const Key('open-search'),
            tooltip: '搜索',
            onPressed: () {
              Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) =>
                      SearchPage(bundle: widget.bundle, api: widget.api),
                ),
              );
            },
            icon: const Icon(Icons.search),
          ),
        ],
      ),
      body: pages[index],
      bottomNavigationBar: NavigationBar(
        selectedIndex: index,
        onDestinationSelected: (value) => setState(() => index = value),
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.article_outlined),
            label: '新闻',
          ),
          NavigationDestination(icon: Icon(Icons.forum_outlined), label: '社区'),
          NavigationDestination(icon: Icon(Icons.functions), label: '开放问题'),
          NavigationDestination(icon: Icon(Icons.person_outline), label: '我的'),
        ],
      ),
    );
  }
}

class NewsTab extends StatefulWidget {
  const NewsTab({super.key, required this.bundle, this.api});

  final DemoBundle bundle;
  final CommunityApi? api;

  @override
  State<NewsTab> createState() => _NewsTabState();
}

class _NewsTabState extends State<NewsTab> {
  late List<Map<String, dynamic>> news = widget.bundle.news;
  late List<Map<String, dynamic>> topTopics = widget.bundle.topTopics;
  late String topicsState = widget.bundle.topicsState;
  String message = '';
  bool loading = false;

  @override
  void initState() {
    super.initState();
    reload();
  }

  Future<void> reload() async {
    final api = widget.api;
    if (api == null) return;
    setState(() {
      loading = true;
      message = '';
    });
    try {
      final home = await api.getPublic('/api/v1/home');
      setState(() {
        news = ((home['news'] as List?) ?? const [])
            .cast<Map<String, dynamic>>();
        topTopics = ((home['topTopics'] as List?) ?? const [])
            .cast<Map<String, dynamic>>();
        topicsState =
            home['topicsState'] as String? ??
            (topTopics.isEmpty ? 'empty' : 'ok');
        loading = false;
        message = '已与网站首页对齐。';
      });
    } on ApiException catch (error) {
      setState(() {
        loading = false;
        message = error.message;
        topicsState = 'error';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      children: [
        if (loading) const ListTile(title: Text('正在读取网站首页…')),
        if (message.isNotEmpty)
          ListTile(key: const Key('home-live-message'), title: Text(message)),
        if (widget.api != null)
          ListTile(
            key: const Key('reload-home'),
            title: const Text('重新读取网站首页'),
            onTap: reload,
          ),
        const ListTile(title: Text('学院新闻')),
        if (news.isEmpty)
          const ListTile(title: Text('暂时没有公开新闻。'))
        else
          for (final item in news)
            ListTile(
              key: Key('news-${item['slug']}'),
              title: Text(item['title'] as String),
              subtitle: Text((item['sourceName'] as String?) ?? ''),
              onTap: () {
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => NewsPage(
                      bundle: widget.bundle,
                      slug: item['slug'] as String,
                      api: widget.api,
                    ),
                  ),
                );
              },
            ),
        const ListTile(title: Text('十大热帖')),
        if (topicsState == 'error' || topicsState == 'unavailable')
          const ListTile(title: Text('热帖暂时不能核对。'))
        else if (topTopics.isEmpty)
          const ListTile(title: Text('暂无热帖。'))
        else
          for (final topic in topTopics)
            ListTile(
              key: Key('topic-${topic['id']}'),
              title: Text('${topic['rank'] ?? ''} ${topic['title']}'.trim()),
              subtitle: Text((topic['communityName'] as String?) ?? ''),
              onTap: () => openDiscussion(
                context,
                widget.bundle,
                topic['id'] as int,
                1,
                api: widget.api,
              ),
            ),
      ],
    );
  }
}

class NewsPage extends StatefulWidget {
  const NewsPage({
    super.key,
    required this.bundle,
    required this.slug,
    this.api,
  });

  final DemoBundle bundle;
  final String slug;
  final CommunityApi? api;

  @override
  State<NewsPage> createState() => _NewsPageState();
}

class _NewsPageState extends State<NewsPage> {
  Map<String, dynamic>? item;
  String? error;
  bool loading = false;

  @override
  void initState() {
    super.initState();
    if (widget.api == null) item = _fixtureItem();
    reload();
  }

  Map<String, dynamic>? _fixtureItem() {
    final row = widget.bundle.news
        .cast<Map<String, dynamic>?>()
        .where((item) => item!['slug'] == widget.slug)
        .firstOrNull;
    if (row == null) return null;
    return {
      ...row,
      'problemUids': widget.slug == 'news-demo-01' ? ['Q-A'] : <String>[],
      'discussion': widget.slug == 'news-demo-01'
          ? {'topicId': 102, 'postNumber': 3}
          : null,
    };
  }

  Future<void> reload() async {
    final api = widget.api;
    if (api == null) return;
    setState(() {
      item = null;
      error = null;
      loading = true;
    });
    try {
      final result = await api.getPublic('/api/v1/news/${widget.slug}');
      if (!mounted) return;
      setState(() {
        item = result;
        loading = false;
      });
    } on ApiException catch (exc) {
      if (!mounted) return;
      setState(() {
        error = exc.message;
        loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        error = '新闻暂时不能读取，请重试。';
        loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final current = item;
    if (current == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('新闻详情')),
        body: Center(
          child: loading
              ? const CircularProgressIndicator()
              : Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(error ?? '这篇内容已经撤下或不存在。'),
                    if (widget.api != null && error != null)
                      TextButton(onPressed: reload, child: const Text('重试')),
                  ],
                ),
        ),
      );
    }
    final problemUids = (current['problemUids'] as List? ?? const [])
        .cast<String>();
    final discussion = current['discussion'] as Map<String, dynamic>?;
    return Scaffold(
      appBar: AppBar(title: Text(current['title'] as String)),
      body: ListView(
        children: [
          ListTile(title: Text((current['summary'] as String?) ?? '')),
          if (current['body'] is String)
            ListTile(title: Text(current['body'] as String)),
          if (current['sourceName'] is String)
            ListTile(
              title: Text('来源：${current['sourceName']}'),
              subtitle: current['sourceUrl'] is String
                  ? SelectableText(current['sourceUrl'] as String)
                  : null,
            ),
          if (problemUids.isNotEmpty)
            ListTile(
              key: const Key('open-problem'),
              title: Text('查看相关问题 ${problemUids.first}'),
              onTap: () => openProblem(
                context,
                widget.bundle,
                uid: problemUids.first,
                api: widget.api,
              ),
            ),
          if (discussion != null)
            ListTile(
              key: const Key('open-floor'),
              title: Text('进入讨论第 ${discussion['postNumber']} 楼'),
              onTap: () => openDiscussion(
                context,
                widget.bundle,
                discussion['topicId'] as int,
                discussion['postNumber'] as int,
                api: widget.api,
              ),
            ),
        ],
      ),
    );
  }
}

class DiscussionPage extends StatefulWidget {
  const DiscussionPage({
    super.key,
    required this.bundle,
    required this.topicId,
    required this.postNumber,
    this.api,
  });

  final DemoBundle bundle;
  final int topicId;
  final int postNumber;
  final CommunityApi? api;

  @override
  State<DiscussionPage> createState() => _DiscussionPageState();
}

class _DiscussionPageState extends State<DiscussionPage> {
  Map<String, dynamic>? discussion;
  String? error;
  bool loading = false;

  @override
  void initState() {
    super.initState();
    discussion = widget.api == null
        ? widget.bundle.discussion(widget.topicId)
        : null;
    reload();
  }

  Future<void> reload() async {
    final api = widget.api;
    if (api == null) return;
    setState(() {
      loading = true;
      error = null;
      discussion = null;
    });
    try {
      final body = await api.getPublic(
        '/api/v1/discussions/${widget.topicId}?postNumber=${widget.postNumber}',
      );
      if (!mounted) return;
      setState(() {
        discussion = body;
        loading = false;
      });
    } on ApiException catch (exc) {
      if (!mounted) return;
      setState(() {
        loading = false;
        error = exc.message;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = discussion;
    if (data == null) {
      return Scaffold(
        appBar: AppBar(title: Text('讨论 ${widget.topicId}')),
        body: Center(
          child: Text(loading ? '正在读取网站讨论…' : error ?? '这个讨论已经撤下或不存在。'),
        ),
      );
    }
    final posts = (data['posts'] as List).cast<Map<String, dynamic>>();
    final target = posts
        .cast<Map<String, dynamic>?>()
        .where((post) => post!['postNumber'] == widget.postNumber)
        .firstOrNull;
    final targetState = data['targetState'] as String?;
    final problemUids = (data['problemUids'] as List? ?? const [])
        .cast<String>();
    final title = data['topic'] is Map
        ? (data['topic'] as Map<String, dynamic>)['title'] as String? ?? '讨论'
        : '讨论';
    return Scaffold(
      appBar: AppBar(title: Text(title)),
      body: ListView(
        children: [
          if (loading) const ListTile(title: Text('正在读取网站讨论…')),
          if (error != null) ListTile(title: Text(error!)),
          if (target != null)
            ListTile(
              key: const Key('quote-floor'),
              title: Text('对第 ${widget.postNumber} 楼提出质疑'),
              onTap: () async {
                final api = widget.api ?? CommunityScope.of(context).api;
                if (api == null || api.token == null) {
                  ScaffoldMessenger.of(context)
                      .showSnackBar(const SnackBar(content: Text('请先登录。')));
                  return;
                }
                try {
                  final result = await api.quoteFloor(
                    topicId: widget.topicId,
                    postNumber: widget.postNumber,
                    excerpt: '仍需紧性假设',
                    sourceMarkdown: '这一步是否还需要紧性假设？',
                    intentId:
                        'app-floor-quote-${widget.topicId}-${widget.postNumber}',
                  );
                  if (context.mounted) {
                    ScaffoldMessenger.of(context).showSnackBar(
                      SnackBar(
                        content: Text(
                          '已引用第 ${widget.postNumber} 楼，新楼层 ${result['postNumber']}',
                        ),
                      ),
                    );
                    await reload();
                  }
                } on ApiException catch (error) {
                  if (context.mounted) {
                    ScaffoldMessenger.of(context)
                        .showSnackBar(SnackBar(content: Text(error.message)));
                  }
                }
              },
            ),
          for (final uid in problemUids)
            ListTile(
              key: Key(uid == 'Q-A' ? 'open-problem' : 'open-problem-$uid'),
              title: Text('相关问题 $uid'),
              onTap: () => openProblem(
                context,
                widget.bundle,
                uid: uid,
                returnTopicId: widget.topicId,
                returnPostNumber: widget.postNumber,
                api: widget.api,
              ),
            ),
          if (target != null)
            ListTile(
              key: const Key('like-floor'),
              title: Text('赞同第 ${widget.postNumber} 楼'),
              subtitle: Text('当前赞同 ${target['likeCount'] ?? 0}'),
              onTap: () async {
                await _likeFloor(context, widget.topicId, widget.postNumber);
                await reload();
              },
            ),
          if (target != null)
            ListTile(
              key: const Key('report-floor'),
              title: Text('举报第 ${widget.postNumber} 楼'),
              subtitle: const Text('举报进入站务队列，不改变风评。'),
              onTap: () =>
                  _reportFloor(context, widget.topicId, widget.postNumber),
            ),
          if (target != null && target['author'] is Map)
            ListTile(
              key: const Key('block-author'),
              title: Text('屏蔽作者 ${(target['author'] as Map)['nickname']}'),
              subtitle: const Text('只从你的个人流移除这位作者，公开页仍可阅读。'),
              onTap: () => _blockAuthor(
                context,
                (target['author'] as Map)['handle'] as String,
              ),
            ),
          if (target == null)
            ListTile(
              title: Text(
                targetState == 'withdrawn'
                    ? '这一楼已经撤下。'
                    : '没有第 ${widget.postNumber} 楼。',
              ),
            ),
          for (final post in posts)
            ListTile(
              key: Key('post-${post['postNumber']}'),
              title: Text(
                '第 ${post['postNumber']} 楼 · 赞同 ${post['likeCount'] ?? 0}',
              ),
              subtitle: _FloorBody(
                text: (post['sourceMarkdown'] as String?) ?? '',
              ),
            ),
        ],
      ),
    );
  }
}

class _FloorBody extends StatelessWidget {
  const _FloorBody({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final pattern = RegExp(r'(\$\$.*?\$\$|```.*?```)', dotAll: true);
    final matches = pattern.allMatches(text).toList();
    if (matches.isEmpty) return Text(text);
    final blocks = <Widget>[];
    var cursor = 0;
    var formulaIndex = 0;
    for (final match in matches) {
      if (match.start > cursor) {
        blocks.add(Text(text.substring(cursor, match.start)));
      }
      final token = match.group(0)!;
      if (token.startsWith(r'$$')) {
        blocks.add(
          Container(
            key: Key('formula-block-${formulaIndex++}'),
            padding: const EdgeInsets.symmetric(vertical: 6),
            decoration: BoxDecoration(
              color: Theme.of(context).colorScheme.surfaceContainerHighest,
              borderRadius: BorderRadius.circular(4),
            ),
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Text(
                token.substring(2, token.length - 2),
                softWrap: false,
              ),
            ),
          ),
        );
      } else {
        blocks.add(
          Container(
            padding: const EdgeInsets.all(8),
            color: Theme.of(context).colorScheme.surfaceContainerHighest,
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Text(
                token.substring(3, token.length - 3),
                softWrap: false,
              ),
            ),
          ),
        );
      }
      cursor = match.end;
    }
    if (cursor < text.length) blocks.add(Text(text.substring(cursor)));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: blocks,
    );
  }
}

class ProblemPage extends StatefulWidget {
  const ProblemPage({
    super.key,
    required this.bundle,
    this.uid = 'Q-A',
    this.returnTopicId,
    this.returnPostNumber,
    this.api,
  });

  final DemoBundle bundle;
  final String uid;
  final int? returnTopicId;
  final int? returnPostNumber;
  final CommunityApi? api;

  @override
  State<ProblemPage> createState() => _ProblemPageState();
}

class _ProblemPageState extends State<ProblemPage> {
  Map<String, dynamic>? problem;
  String? error;
  bool loading = false;

  @override
  void initState() {
    super.initState();
    if (widget.api == null && widget.uid == 'Q-A') {
      problem = widget.bundle.problem;
    }
    reload();
  }

  Future<void> reload() async {
    final api = widget.api;
    if (api == null) return;
    setState(() {
      problem = null;
      error = null;
      loading = true;
    });
    try {
      final result = await api.getPublic('/api/v1/problems/${widget.uid}');
      if (!mounted) return;
      setState(() {
        problem = result;
        loading = false;
      });
    } on ApiException catch (exc) {
      if (!mounted) return;
      setState(() {
        error = exc.message;
        loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        error = '问题档案暂时不能读取，请重试。';
        loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final item = problem;
    if (item == null) {
      return Scaffold(
        appBar: AppBar(title: Text(widget.uid)),
        body: Center(
          child: loading
              ? const CircularProgressIndicator()
              : Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(error ?? '没有这个公开问题。'),
                    if (widget.api != null && error != null)
                      TextButton(onPressed: reload, child: const Text('重试')),
                  ],
                ),
        ),
      );
    }
    final sources = (item['sources'] as List? ?? const [])
        .cast<Map<String, dynamic>>();
    final events = (item['events'] as List? ?? const [])
        .cast<Map<String, dynamic>>();
    final discussions = (item['discussions'] as List? ?? const [])
        .cast<Map<String, dynamic>>();
    return Scaffold(
      appBar: AppBar(title: Text(item['problemUid'] as String)),
      body: ListView(
        children: [
          ListTile(title: Text(item['title'] as String)),
          ListTile(title: Text(item['overallStatusLabel'] as String)),
          ListTile(title: Text(item['statement'] as String)),
          if ((item['assumptions'] as String?)?.isNotEmpty == true)
            ListTile(title: Text('假设：${item['assumptions']}')),
          for (final discussion in discussions)
            ListTile(
              key: const Key('back-floor'),
              title: Text(
                '返回讨论 ${discussion['topicId']} 第 ${discussion['postNumber']} 楼',
              ),
              onTap: () {
                if (widget.returnTopicId == discussion['topicId'] &&
                    widget.returnPostNumber == discussion['postNumber']) {
                  Navigator.of(context).pop();
                  return;
                }
                openDiscussion(
                  context,
                  widget.bundle,
                  discussion['topicId'] as int,
                  discussion['postNumber'] as int,
                  api: widget.api,
                );
              },
            ),
          for (final event in events)
            ListTile(
              key: Key('event-${event['id']}'),
              title: Text(
                '${event['occurredOn']}${event['datePrecision'] == 'year' ? '（只记年份）' : ''} · ${event['sourceTitle'] ?? event['type']}',
              ),
              subtitle: Text(
                '${event['scope']} · ${event['verificationStatus']}',
              ),
            ),
          for (final source in sources)
            ListTile(
              key: Key('source-${source['id']}'),
              title: Text(source['title'] as String),
              subtitle: Text(source['locator'] as String? ?? ''),
              onTap: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => SourcePage(
                    bundle: widget.bundle,
                    sourceId: source['id'] as String,
                    api: widget.api,
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class SourcePage extends StatefulWidget {
  const SourcePage({
    super.key,
    required this.bundle,
    required this.sourceId,
    this.api,
  });

  final DemoBundle bundle;
  final String sourceId;
  final CommunityApi? api;

  @override
  State<SourcePage> createState() => _SourcePageState();
}

class _SourcePageState extends State<SourcePage> {
  Map<String, dynamic>? source;
  String? error;
  bool loading = false;

  @override
  void initState() {
    super.initState();
    if (widget.api == null && widget.sourceId == 'source-01') {
      source = {
        'id': 'source-01',
        'title': '合成讲义：紧性假设笔记',
        'locator': '第 2 节',
        'note': '这是可分发的合成来源，不是正式文献。',
      };
    }
    reload();
  }

  Future<void> reload() async {
    final api = widget.api;
    if (api == null) return;
    setState(() {
      source = null;
      error = null;
      loading = true;
    });
    try {
      final result = await api.getPublic('/api/v1/sources/${widget.sourceId}');
      if (!mounted) return;
      setState(() {
        source = result;
        loading = false;
      });
    } on ApiException catch (exc) {
      if (!mounted) return;
      setState(() {
        error = exc.message;
        loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        error = '来源暂时不能读取，请重试。';
        loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final item = source;
    if (item == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('来源')),
        body: Center(
          child: loading
              ? const CircularProgressIndicator()
              : Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(error ?? '没有这个公开来源。'),
                    if (widget.api != null && error != null)
                      TextButton(onPressed: reload, child: const Text('重试')),
                  ],
                ),
        ),
      );
    }
    return Scaffold(
      appBar: AppBar(title: Text(item['title'] as String)),
      body: ListView(
        children: [
          ListTile(title: Text(item['note'] as String? ?? '')),
          if (item['locator'] is String)
            ListTile(title: Text(item['locator'] as String)),
        ],
      ),
    );
  }
}

class CommunityTab extends StatefulWidget {
  const CommunityTab({super.key, required this.bundle, this.api});

  final DemoBundle bundle;
  final CommunityApi? api;

  @override
  State<CommunityTab> createState() => _CommunityTabState();
}

class _CommunityTabState extends State<CommunityTab> {
  late List<Map<String, dynamic>> communities = widget.bundle.communities;
  String? error;
  bool loading = false;

  @override
  void initState() {
    super.initState();
    reload();
  }

  Future<void> reload() async {
    final api = widget.api;
    if (api == null) return;
    setState(() {
      communities = [];
      error = null;
      loading = true;
    });
    try {
      final body = await api.getPublic('/api/v1/communities');
      final groups = (body['groups'] as List? ?? const [])
          .cast<Map<String, dynamic>>();
      if (!mounted) return;
      setState(() {
        communities = [
          for (final group in groups)
            ...(group['communities'] as List? ?? const [])
                .cast<Map<String, dynamic>>(),
        ];
        loading = false;
      });
    } on ApiException catch (exc) {
      if (!mounted) return;
      setState(() {
        error = exc.message;
        loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        error = '专题暂时不能读取，请重试。';
        loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      children: [
        if (widget.api != null)
          ListTile(
            key: const Key('reload-communities'),
            title: Text(loading ? '正在读取专题…' : '重新读取专题'),
            onTap: loading ? null : reload,
          ),
        if (error != null) ListTile(title: Text(error!)),
        if (error == null && !loading && communities.isEmpty)
          const ListTile(title: Text('暂时没有公开专题。')),
        for (final item in communities)
          ListTile(
            key: Key('community-${item['slug']}'),
            title: Text(item['name'] as String),
            onTap: () => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => CommunityPage(
                  bundle: widget.bundle,
                  slug: item['slug'] as String,
                  name: item['name'] as String,
                  empty: item['empty'] == true,
                  api: widget.api,
                ),
              ),
            ),
          ),
      ],
    );
  }
}

class CommunityPage extends StatefulWidget {
  const CommunityPage({
    super.key,
    required this.bundle,
    required this.slug,
    required this.name,
    required this.empty,
    this.api,
  });

  final DemoBundle bundle;
  final String slug;
  final String name;
  final bool empty;
  final CommunityApi? api;

  @override
  State<CommunityPage> createState() => _CommunityPageState();
}

class _CommunityPageState extends State<CommunityPage> {
  Map<String, dynamic>? community;
  String? error;
  bool loading = false;

  @override
  void initState() {
    super.initState();
    if (widget.api == null) {
      community = widget.empty
          ? widget.bundle.raw['emptyCommunity'] as Map<String, dynamic>
          : {
              'name': widget.name,
              'description': '',
              'empty': false,
              'pinned': [],
              'items': [],
            };
    }
    reload();
  }

  Future<void> reload() async {
    final api = widget.api;
    if (api == null) return;
    setState(() {
      community = null;
      error = null;
      loading = true;
    });
    try {
      final body = await api.getPublic('/api/v1/communities/${widget.slug}');
      if (!mounted) return;
      setState(() {
        community = body;
        loading = false;
      });
    } on ApiException catch (exc) {
      if (!mounted) return;
      setState(() {
        error = exc.message;
        loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        error = '专题暂时不能读取，请重试。';
        loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final item = community;
    if (item == null) {
      return Scaffold(
        appBar: AppBar(title: Text(widget.name)),
        body: Center(
          child: loading
              ? const CircularProgressIndicator()
              : Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(error ?? '专题暂时不能读取。'),
                    if (widget.api != null)
                      TextButton(onPressed: reload, child: const Text('重试')),
                  ],
                ),
        ),
      );
    }
    final pinned = (item['pinned'] as List? ?? const [])
        .cast<Map<String, dynamic>>();
    final topics = (item['items'] as List? ?? const [])
        .cast<Map<String, dynamic>>();
    final unavailable = item['topicsState'] == 'unavailable';
    return Scaffold(
      appBar: AppBar(title: Text(item['name'] as String? ?? widget.name)),
      body: ListView(
        children: [
          if ((item['description'] as String?)?.isNotEmpty == true &&
              !(item['empty'] == true && item['description'] == '这个专题还没有公开主题。'))
            ListTile(title: Text(item['description'] as String)),
          if (unavailable) const ListTile(title: Text('讨论暂时不能核对，请稍后重试。')),
          if (widget.api != null)
            ListTile(
              key: const Key('reload-community'),
              title: const Text('重新读取专题'),
              onTap: reload,
            ),
          if (!unavailable && item['empty'] == true)
            const ListTile(title: Text('这个专题还没有公开主题。')),
          for (final topic in [...pinned, ...topics])
            ListTile(
              key: Key('community-topic-${topic['id']}'),
              title: Text(topic['title'] as String),
              subtitle: Text('${topic['replyCount'] ?? 0} 条回复'),
              onTap: () => openDiscussion(
                context,
                widget.bundle,
                topic['id'] as int,
                1,
                api: widget.api,
              ),
            ),
        ],
      ),
    );
  }
}

class ProblemTab extends StatelessWidget {
  const ProblemTab({super.key, required this.bundle, this.api});

  final DemoBundle bundle;
  final CommunityApi? api;

  @override
  Widget build(BuildContext context) {
    final problem = bundle.problem;
    return ListView(
      children: [
        ListTile(
          key: const Key('problem-Q-A'),
          title: Text('${problem['problemUid']} ${problem['title']}'),
          subtitle: Text(problem['overallStatusLabel'] as String),
          onTap: () => openProblem(context, bundle, api: api),
        ),
      ],
    );
  }
}

int _proofIntentCounter = 0;

String _newProofIntent() =>
    'app-proof-${DateTime.now().microsecondsSinceEpoch}-${_proofIntentCounter++}';

class AccountTab extends StatefulWidget {
  const AccountTab({super.key, this.api});

  final CommunityApi? api;

  @override
  State<AccountTab> createState() => _AccountTabState();
}

class _AccountTabState extends State<AccountTab> {
  final email = TextEditingController(text: 'lin.an@campus.example');
  final password = TextEditingController(text: 'fixture-password');
  final nickname = TextEditingController();
  final bio = TextEditingController();
  final researchAreas = TextEditingController();
  final blockHandle = TextEditingController();
  final confirmation = TextEditingController();
  final title = TextEditingController();
  final body = TextEditingController();
  final appealDecisionId = TextEditingController();
  final appealReason = TextEditingController();
  String message = '发表证明需要验证邮箱。';
  String intentId = _newProofIntent();
  bool publishingProof = false;
  bool proofSubmitted = false;
  bool campusBadgeVisible = false;
  List<Map<String, dynamic>> notifications = const [];
  List<Map<String, dynamic>> reputationEntries = const [];
  int? netPoints;
  String? trustLevel;

  @override
  void dispose() {
    email.dispose();
    password.dispose();
    nickname.dispose();
    bio.dispose();
    researchAreas.dispose();
    blockHandle.dispose();
    confirmation.dispose();
    title.dispose();
    body.dispose();
    appealDecisionId.dispose();
    appealReason.dispose();
    super.dispose();
  }

  Future<void> login() async {
    final api = widget.api;
    if (api == null) return;
    try {
      final result = await api.login(email.text.trim(), password.text);
      final user = result['user'] as Map<String, dynamic>;
      nickname.text = user['nickname'] as String? ?? '';
      bio.text = user['bio'] as String? ?? '';
      researchAreas.text = ((user['researchAreas'] as List?) ?? const []).join(
        '、',
      );
      setState(() {
        campusBadgeVisible = user['campusBadgeVisible'] == true;
        message = '${user['handle']} ${user['forumUserId']}';
      });
      await loadNotifications();
    } on ApiException catch (error) {
      setState(() => message = error.message);
    }
  }

  Future<void> saveProfile() async {
    final api = widget.api;
    if (api == null || api.token == null) {
      setState(() => message = '请先登录。');
      return;
    }
    try {
      final areas = researchAreas.text
          .split(RegExp(r'[、,，]'))
          .map((item) => item.trim())
          .where((item) => item.isNotEmpty)
          .toList();
      final result = await api.updateProfile(
        nickname: nickname.text.trim(),
        bio: bio.text,
        researchAreas: areas,
        campusBadgeVisible: campusBadgeVisible,
      );
      setState(() => message = '公开资料已更新。校内标识 ${result['campusBadge']}');
    } on ApiException catch (error) {
      setState(() => message = error.message);
    }
  }

  Future<void> loadNotifications() async {
    final api = widget.api;
    if (api == null || api.token == null) {
      setState(() => message = '请先登录。');
      return;
    }
    try {
      final result = await api.getMine('/api/v1/me/notifications');
      setState(() {
        notifications = (result['items'] as List).cast<Map<String, dynamic>>();
        message = notifications.isEmpty
            ? '还没有通知。'
            : '通知 ${notifications.length} 条';
      });
    } on ApiException catch (error) {
      setState(() => message = error.message);
    }
  }

  Future<void> openNotification(Map<String, dynamic> item) async {
    final api = widget.api;
    if (api == null || api.token == null) return;
    try {
      await api.markNotificationRead(item['id'] as String);
      await loadNotifications();
      setState(
        () => message =
            '已读 ${item['id']} · ${item['topicId']}/${item['postNumber']}',
      );
    } on ApiException catch (error) {
      setState(() => message = error.message);
    }
  }

  Future<void> publish() async {
    if (publishingProof || proofSubmitted) return;
    final api = widget.api;
    if (api == null || api.token == null) {
      setState(() => message = '请先登录。');
      return;
    }
    setState(() => publishingProof = true);
    try {
      final result = await api.createProof(
        title: title.text.trim(),
        sourceMarkdown: body.text.trim(),
        intentId: intentId,
        problemUid: 'Q-A',
      );
      if (!mounted) return;
      setState(() {
        message = '主题 ${result['topicId']} ${result['state']}';
        proofSubmitted = true;
      });
    } on ApiException catch (error) {
      if (mounted) setState(() => message = error.message);
    } catch (_) {
      if (mounted) {
        setState(() => message = '提交遇到网络错误。请保持内容不变后重试。');
      }
    } finally {
      if (mounted) setState(() => publishingProof = false);
    }
  }

  void proofDraftChanged() {
    if (!proofSubmitted) return;
    setState(() {
      proofSubmitted = false;
      intentId = _newProofIntent();
      message = '证明内容已更改，可以作为新的提交发送。';
    });
  }

  Future<void> logout() async {
    final api = widget.api;
    if (api == null || api.token == null) {
      setState(() => message = '请先登录。');
      return;
    }
    try {
      await api.logout();
      setState(() => message = '已退出这一台设备，社区账号还在。');
    } on ApiException catch (error) {
      setState(() => message = error.message);
    }
  }

  Future<void> blockHandleNow(bool enabled) async {
    final api = widget.api;
    final handle = blockHandle.text.trim();
    if (api == null || api.token == null) {
      setState(() => message = '请先登录。');
      return;
    }
    try {
      final result = enabled
          ? await api.blockUser(handle)
          : await api.unblockUser(handle);
      setState(
        () => message = enabled
            ? '已屏蔽 ${result['handle']}。公开页仍可阅读。'
            : '已解除屏蔽 ${result['handle']}。',
      );
    } on ApiException catch (error) {
      setState(() => message = error.message);
    }
  }

  Future<void> closeAccount() async {
    final api = widget.api;
    if (api == null || api.token == null) {
      setState(() => message = '请先登录。');
      return;
    }
    try {
      final result = await api.closeAccount(
        email: email.text.trim(),
        password: password.text,
        confirmation: confirmation.text.trim(),
        intentId: 'app-close-01',
      );
      setState(
        () => message = '注销回执 ${result['closureId']}。网页、小程序和 App 的登录都已失效。',
      );
    } on ApiException catch (error) {
      setState(() => message = error.message);
    }
  }

  Future<void> loadReputation() async {
    final api = widget.api;
    if (api == null || api.token == null) {
      setState(() => message = '请先登录。');
      return;
    }
    try {
      final result = await api.getMine('/api/v1/me/reputation');
      setState(() {
        netPoints = result['netPoints'] as int?;
        trustLevel = result['publicTrustLevel'] as String?;
        reputationEntries = ((result['entries'] as List?) ?? const [])
            .cast<Map<String, dynamic>>();
        message = '风评 ${result['netPoints']} ${result['publicTrustLevel']}';
      });
    } on ApiException catch (error) {
      setState(() => message = error.message);
    }
  }

  Future<void> submitAppeal() async {
    final api = widget.api;
    if (api == null || api.token == null) {
      setState(() => message = '请先登录。');
      return;
    }
    try {
      final result = await api.appeal(
        decisionId: appealDecisionId.text.trim(),
        reason: appealReason.text.trim(),
      );
      setState(() => message = '申诉 ${result['appealId']} 已交给另一位站务。');
      await loadReputation();
    } on ApiException catch (error) {
      setState(() => message = error.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.only(bottom: 120),
      children: [
        ListTile(title: Text(message)),
        TextField(
          key: const Key('login-email'),
          controller: email,
          decoration: const InputDecoration(labelText: '邮箱'),
        ),
        TextField(
          key: const Key('login-password'),
          controller: password,
          obscureText: true,
          decoration: const InputDecoration(labelText: '密码'),
        ),
        ListTile(
          key: const Key('login-button'),
          title: const Text('登录'),
          onTap: login,
        ),
        TextField(
          key: const Key('proof-title'),
          controller: title,
          enabled: !publishingProof,
          decoration: const InputDecoration(labelText: '证明标题'),
          onChanged: (_) => proofDraftChanged(),
        ),
        TextField(
          key: const Key('proof-body'),
          controller: body,
          enabled: !publishingProof,
          decoration: const InputDecoration(labelText: '证明正文'),
          onChanged: (_) => proofDraftChanged(),
        ),
        ListTile(
          key: const Key('publish-proof'),
          title: Text(
            publishingProof
                ? '提交中…'
                : proofSubmitted
                ? '已提交；修改后可再发'
                : '发表证明',
          ),
          onTap: publishingProof || proofSubmitted ? null : publish,
        ),
        TextField(
          key: const Key('profile-nickname'),
          controller: nickname,
          decoration: const InputDecoration(labelText: '昵称'),
        ),
        TextField(
          key: const Key('profile-bio'),
          controller: bio,
          decoration: const InputDecoration(labelText: '简介'),
        ),
        TextField(
          key: const Key('profile-areas'),
          controller: researchAreas,
          decoration: const InputDecoration(labelText: '研究方向'),
        ),
        SwitchListTile(
          key: const Key('profile-badge'),
          title: const Text('公开显示校内标识'),
          value: campusBadgeVisible,
          onChanged: (value) => setState(() => campusBadgeVisible = value),
        ),
        ListTile(
          key: const Key('save-profile'),
          title: const Text('保存公开资料'),
          onTap: saveProfile,
        ),
        ListTile(
          key: const Key('load-notifications'),
          title: const Text('站内通知'),
          onTap: loadNotifications,
        ),
        for (final item in notifications)
          ListTile(
            key: Key('notice-${item['id']}'),
            title: Text(item['body'] as String),
            subtitle: Text(
              '${item['read'] == true ? '已读' : '未读'} · ${item['topicId']}/${item['postNumber']}',
            ),
            onTap: () => openNotification(item),
          ),
        ListTile(
          key: const Key('load-reputation'),
          title: const Text('本人风评'),
          onTap: loadReputation,
        ),
        if (netPoints != null)
          ListTile(
            key: const Key('reputation-summary'),
            title: Text('净分 $netPoints · $trustLevel'),
            subtitle: const Text('扣分理由只给本人看。申诉由另一位站务处理。'),
          ),
        for (final entry in reputationEntries)
          ListTile(
            key: Key('reputation-${entry['decisionId']}'),
            title: Text('${entry['pointsDelta']} · ${entry['reason']}'),
            subtitle: Text(
              '申诉 ${entry['appealState']} · ${entry['topicId']}/${entry['postNumber']}',
            ),
            onTap: () {
              appealDecisionId.text = entry['decisionId'] as String? ?? '';
              setState(() => message = '已选决定 ${entry['decisionId']}');
            },
          ),
        TextField(
          key: const Key('appeal-decision-id'),
          controller: appealDecisionId,
          decoration: const InputDecoration(labelText: '决定编号'),
        ),
        TextField(
          key: const Key('appeal-reason'),
          controller: appealReason,
          decoration: const InputDecoration(labelText: '申诉理由'),
        ),
        ListTile(
          key: const Key('submit-appeal'),
          title: const Text('提交申诉'),
          onTap: submitAppeal,
        ),
        TextField(
          key: const Key('block-handle'),
          controller: blockHandle,
          decoration: const InputDecoration(labelText: '屏蔽用户名'),
        ),
        ListTile(
          key: const Key('block-user'),
          title: const Text('屏蔽这位用户'),
          onTap: () => blockHandleNow(true),
        ),
        ListTile(
          key: const Key('unblock-user'),
          title: const Text('解除屏蔽'),
          onTap: () => blockHandleNow(false),
        ),
        const ListTile(
          title: Text('支持联系 support@campus.example。演示环境不会向外发送邮件。'),
        ),
        ListTile(
          key: const Key('logout-device'),
          title: const Text('退出这一台设备'),
          onTap: logout,
        ),
        const ListTile(
          title: Text(
            '注销会让网页、小程序和 App 一起退出。已公开的帖子和楼层仍保留。这不是只退出这一台设备，也不是只解除微信绑定。',
          ),
        ),
        TextField(
          key: const Key('closure-confirmation'),
          controller: confirmation,
          decoration: const InputDecoration(labelText: '确认语'),
        ),
        ListTile(
          key: const Key('close-account'),
          title: const Text('注销社区账号'),
          onTap: closeAccount,
        ),
      ],
    );
  }
}

class SearchPage extends StatefulWidget {
  const SearchPage({super.key, required this.bundle, this.api});

  final DemoBundle bundle;
  final CommunityApi? api;

  @override
  State<SearchPage> createState() => _SearchPageState();
}

class _SearchPageState extends State<SearchPage> {
  final controller = TextEditingController();
  List<Map<String, dynamic>> items = const [];
  String message = '请输入要查找的内容。';
  bool loading = false;

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  Future<void> runQuery() async {
    final query = controller.text.trim();
    if (query.isEmpty) {
      setState(() {
        items = const [];
        message = '请输入要查找的内容。';
      });
      return;
    }
    final api = widget.api ?? CommunityScope.of(context).api;
    if (api == null) {
      final found = widget.bundle.search(query);
      setState(() {
        items = found;
        message = found.isEmpty ? '没有找到公开内容。' : '';
      });
      return;
    }
    setState(() {
      loading = true;
      message = '';
    });
    try {
      final body = await api.getPublic(
        '/api/v1/search?q=${Uri.encodeQueryComponent(query)}',
      );
      final found = ((body['items'] as List?) ?? const [])
          .cast<Map<String, dynamic>>();
      setState(() {
        items = found;
        loading = false;
        message = found.isEmpty ? '没有找到公开内容。' : '与网站搜索一致。';
      });
    } on ApiException catch (error) {
      setState(() {
        loading = false;
        items = const [];
        message = error.message;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('搜索')),
      body: ListView(
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: TextField(
              key: const Key('search-box'),
              controller: controller,
              decoration: const InputDecoration(labelText: '搜索'),
            ),
          ),
          ListTile(
            key: const Key('run-search'),
            title: Text(loading ? '搜索中…' : '搜索'),
            onTap: loading ? null : runQuery,
          ),
          if (message.isNotEmpty)
            ListTile(key: const Key('search-message'), title: Text(message)),
          for (final item in items)
            ListTile(
              key: Key('hit-${item['id']}'),
              title: Text(item['title'] as String),
              onTap: () {
                if (item['kind'] == 'problem') {
                  openProblem(
                    context,
                    widget.bundle,
                    uid: item['id'] as String,
                    api: widget.api,
                  );
                } else if (item['kind'] == 'discussion' && item['id'] != null) {
                  openDiscussion(
                    context,
                    widget.bundle,
                    item['id'] as int,
                    1,
                    api: widget.api,
                  );
                }
              },
            ),
        ],
      ),
    );
  }
}

Future<void> _likeFloor(
  BuildContext context,
  int topicId,
  int postNumber,
) async {
  final api = CommunityScope.of(context).api;
  if (api == null || api.token == null) {
    ScaffoldMessenger.of(context)
        .showSnackBar(const SnackBar(content: Text('请先登录。')));
    return;
  }
  try {
    final result = await api.likeFloor(
      topicId: topicId,
      postNumber: postNumber,
    );
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('第 $postNumber 楼赞同 ${result['likeCount']}')),
      );
    }
  } on ApiException catch (error) {
    if (context.mounted) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(error.message)));
    }
  }
}

Future<void> _reportFloor(
  BuildContext context,
  int topicId,
  int postNumber,
) async {
  final api = CommunityScope.of(context).api;
  if (api == null || api.token == null) {
    ScaffoldMessenger.of(context)
        .showSnackBar(const SnackBar(content: Text('请先登录。')));
    return;
  }
  try {
    final result = await api.reportFloor(
      topicId: topicId,
      postNumber: postNumber,
      note: '这是行为问题，不是数学质疑。',
      intentId: 'app-floor-report-$topicId-$postNumber',
    );
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('已受理 ${result['reportId']}。风评没有因此变化。')),
      );
    }
  } on ApiException catch (error) {
    if (context.mounted) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(error.message)));
    }
  }
}

Future<void> _blockAuthor(BuildContext context, String handle) async {
  final api = CommunityScope.of(context).api;
  if (api == null || api.token == null) {
    ScaffoldMessenger.of(context)
        .showSnackBar(const SnackBar(content: Text('请先登录。')));
    return;
  }
  try {
    await api.blockUser(handle);
    if (context.mounted) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text('已屏蔽 $handle。公开页仍可阅读。')));
    }
  } on ApiException catch (error) {
    if (context.mounted) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(error.message)));
    }
  }
}

void openDiscussion(
  BuildContext context,
  DemoBundle bundle,
  int topicId,
  int postNumber, {
  CommunityApi? api,
}) {
  Navigator.of(context).push(
    MaterialPageRoute<void>(
      builder: (_) => DiscussionPage(
        bundle: bundle,
        topicId: topicId,
        postNumber: postNumber,
        api: api ?? CommunityScope.of(context).api,
      ),
    ),
  );
}

void openProblem(
  BuildContext context,
  DemoBundle bundle, {
  String uid = 'Q-A',
  int? returnTopicId,
  int? returnPostNumber,
  CommunityApi? api,
}) {
  Navigator.of(context).push(
    MaterialPageRoute<void>(
      builder: (_) => ProblemPage(
        bundle: bundle,
        uid: uid,
        returnTopicId: returnTopicId,
        returnPostNumber: returnPostNumber,
        api: api ?? CommunityScope.of(context).api,
      ),
    ),
  );
}
