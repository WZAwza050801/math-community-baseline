import 'package:community_app/catalog.dart';
import 'package:community_app/community_api.dart';
import 'package:community_app/read_path.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  late DemoBundle bundle;

  setUp(() {
    bundle = DemoBundle.loadFile('../contracts/v1/demo.json');
  });

  test('shared fixture keeps the website ids', () {
    expect(bundle.topTopicIds, [102, 101, 103, 104, 105, 106, 107, 108, 109, 110]);
    expect(bundle.floorLink['topicId'], 102);
    expect(bundle.floorLink['postNumber'], 3);
    expect(bundle.problem['problemUid'], 'Q-A');
    expect(bundle.problem['overallStatus'], 'pending_verification');
  });

  testWidgets('news reaches floor 3, the problem, the source, and back', (WidgetTester tester) async {
    await tester.pumpWidget(CommunityApp(bundle: bundle));
    await tester.tap(find.byKey(const Key('news-news-demo-01')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('open-floor')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('post-3')), findsOneWidget);
    expect(find.textContaining('pmatrix'), findsOneWidget);
    expect(find.textContaining('\$100'), findsOneWidget);

    await tester.tap(find.byKey(const Key('open-problem')));
    await tester.pumpAndSettle();
    expect(find.text('当前状态待核验'), findsOneWidget);
    expect(find.text('2024（只记年份）'), findsOneWidget);

    await tester.tap(find.byKey(const Key('open-source')));
    await tester.pumpAndSettle();
    expect(find.text('合成讲义：紧性假设笔记'), findsOneWidget);
    await tester.tap(find.byKey(const Key('back-floor')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('post-3')), findsOneWidget);
  });

  testWidgets('search, empty community, and missing discussion', (WidgetTester tester) async {
    await tester.pumpWidget(CommunityApp(bundle: bundle));
    await tester.tap(find.byKey(const Key('open-search')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('search-box')), '数论');
    await tester.tap(find.byKey(const Key('run-search')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('hit-Q-A')), findsOneWidget);

    Navigator.of(tester.element(find.byType(SearchPage))).pop();
    await tester.pumpAndSettle();
    await tester.tap(find.text('社区'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('community-empty-seminar')));
    await tester.pumpAndSettle();
    expect(find.text('这个专题还没有公开主题。'), findsOneWidget);

    Navigator.of(tester.element(find.text('这个专题还没有公开主题。'))).pop();
    await tester.pumpAndSettle();
    openDiscussion(tester.element(find.text('数学社区')), bundle, 999, 3);
    await tester.pumpAndSettle();
    expect(find.text('这个讨论已经撤下或不存在。'), findsOneWidget);
  });

  testWidgets('report, block, logout, and closure use different actions', (WidgetTester tester) async {
    final calls = <String>[];
    final api = CommunityApi(
      origin: 'http://127.0.0.1',
      send: (method, path, json, token) async {
        calls.add('$method $path');
        if (path == '/api/v1/home') {
          return {
            'news': bundle.news,
            'topTopics': bundle.topTopics,
            'topicsState': 'ok',
          };
        }
        if (path.startsWith('/api/v1/discussions/')) {
          return bundle.discussion(102)!;
        }
        if (path.endsWith('/like')) {
          return {'liked': true, 'likeCount': 1};
        }
        if (path == '/api/v1/reports') {
          return {'reportId': 'rep-widget', 'pointsChanged': false, 'state': 'open'};
        }
        if (path.startsWith('/api/v1/me/blocks/')) {
          return {'handle': path.split('/').last, 'blocked': method == 'PUT'};
        }
        if (path == '/api/v1/me/reputation') {
          return {
            'netPoints': 7,
            'publicTrustLevel': 'member',
            'entries': [
              {
                'decisionId': 'dec-widget',
                'reason': '测试扣分',
                'pointsDelta': -3,
                'appealState': 'none',
                'topicId': 102,
                'postNumber': 2,
              }
            ],
          };
        }
        if (path == '/api/v1/me/appeals') {
          return {'appealId': 'apl-widget', 'state': 'open'};
        }
        if (path == '/api/v1/auth/logout') {
          return {'ok': true, 'accountClosed': false};
        }
        if (path == '/api/v1/account/closure') {
          return {'closureId': 'cls-widget', 'duplicate': false, 'wechatUnbindOnly': false};
        }
        return {};
      },
    );
    api.token = 'session-token';
    await tester.pumpWidget(CommunityApp(bundle: bundle, api: api));
    await tester.pumpAndSettle();
    expect(calls, contains('GET /api/v1/home'));
    await tester.tap(find.byKey(const Key('news-news-demo-01')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('open-floor')));
    await tester.pumpAndSettle();
    expect(calls.any((call) => call.contains('/api/v1/discussions/102')), isTrue);
    await tester.ensureVisible(find.byKey(const Key('like-floor')));
    await tester.tap(find.byKey(const Key('like-floor')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('report-floor')));
    await tester.tap(find.byKey(const Key('report-floor')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('block-author')));
    await tester.tap(find.byKey(const Key('block-author')));
    await tester.pumpAndSettle();
    expect(calls.any((call) => call.contains('/like')), isTrue);
    expect(calls, contains('POST /api/v1/reports'));
    expect(calls.any((call) => call.startsWith('PUT /api/v1/me/blocks/')), isTrue);

    Navigator.of(tester.element(find.byType(DiscussionPage))).pop();
    await tester.pumpAndSettle();
    Navigator.of(tester.element(find.byKey(const Key('open-floor')))).pop();
    await tester.pumpAndSettle();
    await tester.tap(find.text('我的'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('login-email')), findsOneWidget);
    final accountScroll = find.descendant(
      of: find.byType(AccountTab),
      matching: find.byWidgetPredicate(
        (widget) => widget is Scrollable && widget.axisDirection == AxisDirection.down,
      ),
    );
    await tester.scrollUntilVisible(find.byKey(const Key('load-reputation')), 400, scrollable: accountScroll);
    await tester.tap(find.byKey(const Key('load-reputation')));
    await tester.pumpAndSettle();
    expect(calls, contains('GET /api/v1/me/reputation'));
    await tester.scrollUntilVisible(find.byKey(const Key('reputation-dec-widget')), 200, scrollable: accountScroll);
    await tester.tap(find.byKey(const Key('reputation-dec-widget')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('appeal-reason')), '这是独立申诉。');
    await tester.scrollUntilVisible(find.byKey(const Key('submit-appeal')), 200, scrollable: accountScroll);
    await tester.tap(find.byKey(const Key('submit-appeal')));
    await tester.pumpAndSettle();
    expect(calls, contains('POST /api/v1/me/appeals'));
    await tester.scrollUntilVisible(find.byKey(const Key('block-handle')), 400, scrollable: accountScroll);
    await tester.enterText(find.byKey(const Key('block-handle')), 'qiao-bei');
    await tester.scrollUntilVisible(find.byKey(const Key('block-user')), 200, scrollable: accountScroll);
    await tester.tap(find.byKey(const Key('block-user')));
    await tester.pumpAndSettle();
    expect(calls, contains('PUT /api/v1/me/blocks/qiao-bei'));
    await tester.scrollUntilVisible(find.textContaining('不是只退出这一台设备'), 400, scrollable: accountScroll);
    expect(find.textContaining('不是只解除微信绑定'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('closure-confirmation')), '注销社区账号');
    await tester.scrollUntilVisible(find.byKey(const Key('close-account')), 200, scrollable: accountScroll);
    await tester.drag(accountScroll, const Offset(0, -220));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('close-account')));
    await tester.pumpAndSettle();
    expect(calls, contains('POST /api/v1/account/closure'));
    expect(api.token, isNull);
  });
}
