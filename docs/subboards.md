# Two board levels

Choose **Boards** for the top-level directory. Open a project such as DynaHail and choose **＋ Subboard** to create Vehicles inside it. Open a child card to see its own pins. Use the parent name in **All boards / DynaHail / Vehicles** to return. **＋ Board** always creates a top-level board in a space. **Add pin** defaults to the currently open board. From Recent or Favorites choose an explicit destination.

There are at most two levels in a space. Every regular top-level board and every subboard can hold images, notes and links. The space Inbox remains a standalone destination. Naming a regular board Inbox does not grant special behavior. There is no move, reparent, board delete or recursive action. Removing a pin membership affects only the selected board. Agents must still obtain owner review for removal.

## Scope and discovery

| Access | Visible in Boards | Creation |
|---|---|---|
| Owner | All top-level boards, with children inside each | Both levels |
| Whole-space agent | All boards in the granted space, including future boards | Both levels with create. Adding pins separately requires add. |
| Exact parent agent or household login | Only that board, without child cards, IDs or counts | No board creation. Household logins can add pins, agents need add. |
| Exact child agent or household login | Child appears standalone, without its parent or siblings | Same limits as an exact parent grant |

Granting a space includes future private projects within it. Grant a single board when narrower access is needed. To give access to a subboard, pick its parent / child path in the owner account dialog. A grant never propagates through a parent link. Deliberately filing the same pin on multiple boards makes its content available in each, while membership information remains filtered.

- The cover uses the latest direct image membership. A project with no own image shows its initial. Opening it still shows accessible child cards.
- Inside a board, pin listing and search are direct only. Global Recent, Favorites and search deduplicate across visible memberships. Search indexes pin metadata and does not traverse the board hierarchy.
- Export downloads direct pins and their sanitized media only. The ZIP never embeds child catalogs or counts. As in browse, board metadata includes a parent ID only when the caller can also read that parent. A restore archive is a separate operator-only copy of the whole catalog.
- MCP discovery still advertises **board** only to principals with create. Its optional **parent** argument is also accepted by POST /api/do/board. Use **browse** without a board to obtain a flat list of visible boards. The optional parent field links authorized children to visible top-level boards. The inbox flag marks the system Inbox. Supply board to narrow the pin page. No new token scope or required argument was introduced.

For example, with corkctl configured as in [agent access](tools.md), supply a visible space ID and project board ID. Keep the key stable for retries of this exact request.

```bash
printf '{"space":"%s","parent":"%s","title":"Vehicles","idempotency_key":"vehicles-1"}' "$space" "$board" | corkctl "$url" board
```

Top-level requests may omit parent or supply null. A different parent changes the idempotency fingerprint. The writer transaction revalidates the actor, space and current parent before replay or insertion. A nonexistent, inaccessible or wrong-space parent returns 404 when the space itself is authorized. A visible subboard or system Inbox cannot be a parent (422). SQLite additionally checks insertions, prevents changes to placement and restricts deletion of referenced parents.

## Upgrade and rollback

Stop the flat instance and take a verified private c001 backup with its original image before upgrading. Keep that image and volume untouched. Follow [the isolated recovery drill](operations.md) using the new image for restore to a fresh volume. Both c001 and c002 backups are accepted. Legacy restore migrates in a temporary directory and verifies the result before promotion. Restore clears sessions and agent credentials. Sign in again and issue fresh tokens. Household board assignments persist.

Starting this build directly on an existing c001 database also runs a locked Alembic migration with Joinery's pre-migration snapshot. Existing boards retain their IDs and become top-level. The oldest board in each space is marked as its system Inbox because c001 created it in the same transaction as the space. Pins, memberships, favorites and active grants survive in-place migration. An exact board grant retains its previous extent. A space grant includes future children. For rollback use the untouched previous database and matching image. Do not start a c001 binary against c002 or expect new writes to be in the old copy.
