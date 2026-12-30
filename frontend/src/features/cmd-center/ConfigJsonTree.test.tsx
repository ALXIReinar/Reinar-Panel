import { ConfigJsonTree } from '@/features/cmd-center/ConfigJsonTree';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

function ArrayTreeHarness() {
  const [items, setItems] = useState([
    { tag: 'first', port: 443 },
    { tag: 'second', port: 8443 },
  ]);

  return (
    <ConfigJsonTree
      data={{ inbounds: items }}
      onDeletePath={(path) => {
        if (path[0] === 'inbounds' && typeof path[1] === 'number') {
          setItems((prev) => prev.filter((_, idx) => idx !== path[1]));
        }
      }}
    />
  );
}

describe('ConfigJsonTree (Major-6 & P2 #16)', () => {
  // Ловит перенос состояния expanded с удалённого элемента [0] на оставшийся элемент [1]
  it('does not inherit expanded state when deleting array item [0]', async () => {
    const user = userEvent.setup();
    render(<ArrayTreeHarness />);

    // Раскрываем [0], а [1] оставляем свёрнутым
    await user.click(screen.getByRole('button', { name: 'Expand [0]' }));
    expect(screen.getByText('"first"')).toBeInTheDocument();
    expect(screen.queryByText('"second"')).not.toBeInTheDocument();

    // Удаляем [0] — оставшийся элемент "second" становится [0] и должен остаться свёрнутым
    await user.click(screen.getByRole('button', { name: 'Remove inbounds.0' }));
    expect(screen.queryByText('"first"')).not.toBeInTheDocument();
    expect(screen.queryByText('"second"')).not.toBeInTheDocument();
  });

  // Ловит размонтирование дерева при временной синтаксической ошибке JSON и проверяет onSelectPath
  it('keeps tree mounted with invalid hint when isStaleInvalid=true and fires onSelectPath', async () => {
    const user = userEvent.setup();
    const onSelectPath = vi.fn();
    render(
      <ConfigJsonTree
        data={{ inbounds: [{ port: 443 }] }}
        isStaleInvalid
        onSelectPath={onSelectPath}
        onDeletePath={vi.fn()}
      />,
    );

    expect(screen.getByText('Fix JSON syntax to update tree')).toBeInTheDocument();
    await user.click(screen.getByText('inbounds'));
    expect(onSelectPath).toHaveBeenCalledWith(['inbounds']);
  });
});
