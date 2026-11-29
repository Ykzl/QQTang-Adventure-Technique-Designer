from collections import defaultdict, deque


def max_damage_multiplier(width, height, bubbles, obstacles):
    """
    计算整个招法过程中出现的最大单次伤害倍率。
    """

    EXPLODE_RANGE = 3
    directions = [(0, -1), (0, 1), (-1, 0), (1, 0)]

    # ----------------------------------
    # 1. 整理障碍物
    # ----------------------------------
    obstacle_set = set()
    for obs in obstacles:
        obstacle_set.add((obs["x"], obs["y"]))

    # ----------------------------------
    # 2. 整理泡泡数据
    # ----------------------------------
    bubble_data = {}
    after_groups = defaultdict(list)
    after_map = {}

    for bubble in bubbles:
        bid = bubble["id"]
        pos = bubble["pos"]
        x, y = pos["x"], pos["y"]
        after = bubble["after"]

        if bid in bubble_data:
            raise ValueError(f"重复的泡泡 ID: {bid}")

        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"泡泡 {bid} 超出地图范围")

        if (x, y) in obstacle_set:
            raise ValueError(f"泡泡 {bid} 位于障碍物上")

        if not isinstance(after, int) or after < 0:
            raise ValueError(f"泡泡 {bid} 的 after 参数无效")

        bubble_data[bid] = (x, y)
        after_map[bid] = after
        after_groups[after].append(bid)

    for bid, after in after_map.items():
        if after == 0:
            continue
        if after == bid:
            raise ValueError(f"泡泡 {bid} 的 after 不能指向自身")
        if after not in bubble_data:
            raise ValueError(f"泡泡 {bid} 的 after={after} 引用了不存在的泡泡")

    # ----------------------------------
    # 3. 初始化
    # ----------------------------------
    placed = set(after_groups[0])
    exploded = set()

    # (x, y) -> 当前活跃（已放置但未爆炸）的泡泡 ID
    active_position = {}

    # 初始放置的泡泡不能同格同时存在（它们都还没爆炸）
    for bid in placed:
        x, y = bubble_data[bid]
        if (x, y) in active_position:
            raise ValueError(
                f"初始放置时，泡泡 {bid} 与泡泡 {active_position[(x, y)]} "
                f"位于同一格且均未爆炸"
            )
        active_position[(x, y)] = bid

    damage_map = defaultdict(int)

    max_multiplier = 0
    max_pos = None
    exploded_by = {}

    # ----------------------------------
    # 4. 逐轮引爆
    # ----------------------------------
    while True:
        available = placed - exploded
        if not available:
            break

        first_id = min(available)
        exploded_before_round = set(exploded)

        # 本轮开始时所有活跃泡泡的位置。
        # 在本轮连锁引爆中，这些位置会一直作为阻挡物，即使对应泡泡已经爆炸。
        blocking_positions = set(active_position.keys())

        queue = deque([first_id])
        queued = {first_id}
        round_exploded = set()

        # ----------------------------------
        # 5. BFS 连锁引爆
        # ----------------------------------
        while queue:
            bid = queue.popleft()
            if bid in exploded:
                continue

            exploded.add(bid)
            round_exploded.add(bid)

            x, y = bubble_data[bid]

            # 该泡泡爆炸后，从活跃位置中移除
            if active_position.get((x, y)) == bid:
                del active_position[(x, y)]
            else:
                raise ValueError(
                    f"泡泡 {bid} 爆炸时，其位置上的活跃泡泡不是自身"
                )

            damage_map[(x, y)] += 1
            if damage_map[(x, y)] > max_multiplier:
                max_multiplier = damage_map[(x, y)]
                max_pos = (x, y)

            for dx, dy in directions:
                for distance in range(1, EXPLODE_RANGE + 1):
                    nx = x + dx * distance
                    ny = y + dy * distance
                    cell = (nx, ny)

                    if not (0 <= nx < width and 0 <= ny < height):
                        break

                    if cell in obstacle_set:
                        break

                    damage_map[cell] += 1
                    if damage_map[cell] > max_multiplier:
                        max_multiplier = damage_map[cell]
                        max_pos = cell

                    # 本轮开始时存在的泡泡位置会阻挡射线。
                    # 注意：即使该位置上的泡泡已经在本轮中爆炸，它仍然阻挡。
                    if cell in blocking_positions:
                        target_id = active_position.get(cell)

                        if (
                            target_id is not None
                            and target_id in placed
                            and target_id not in exploded_before_round
                        ):
                            if target_id not in exploded and target_id not in queued:
                                queue.append(target_id)
                                queued.add(target_id)
                        break

        exploded_by[first_id] = round_exploded

        # 本轮爆炸的泡泡，其 after 组泡泡现在放置
        for exploded_id in round_exploded:
            for new_bid in after_groups[exploded_id]:
                nx, ny = bubble_data[new_bid]
                if (nx, ny) in active_position:
                    raise ValueError(
                        f"泡泡 {new_bid} 放置时，同格已有未爆炸泡泡 "
                        f"{active_position[(nx, ny)]}"
                    )
                active_position[(nx, ny)] = new_bid
                placed.add(new_bid)

    if len(exploded) != len(bubble_data):
        missing = set(bubble_data) - exploded
        raise ValueError(f"存在未能引爆的泡泡: {sorted(missing)}")

    return {
        "max_damage_multiplier": max_multiplier,
        "max_damage_pos": max_pos,
        "exploded_by": {start: sorted(chain) for start, chain in exploded_by.items()},
    }


bubbles = [
    {"id": 1, "pos": {"x": 2, "y": 5}, "after": 0},
    {"id": 2, "pos": {"x": 1, "y": 3}, "after": 0},
    {"id": 3, "pos": {"x": 0, "y": 4}, "after": 0},
    {"id": 4, "pos": {"x": 3, "y": 6}, "after": 0},
    {"id": 5, "pos": {"x": 3, "y": 4}, "after": 0},
    {"id": 6, "pos": {"x": 2, "y": 4}, "after": 0},
    {"id": 7, "pos": {"x": 2, "y": 2}, "after": 0},
    {"id": 8, "pos": {"x": 1, "y": 1}, "after": 1},
    {"id": 9, "pos": {"x": 2, "y": 1}, "after": 1},
]

obstacles = [{"x": 3, "y": 3}]

result = max_damage_multiplier(99, 99, bubbles, obstacles)
print(result)