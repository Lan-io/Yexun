import { Component, type ReactNode } from "react";

/** A page that throws leaves the frame standing. Moving to another page or night tries again. */
export class Guard extends Component<{ at: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidUpdate(prev: { at: string }) {
    if (this.state.failed && prev.at !== this.props.at) this.setState({ failed: false });
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="note missing" role="alert">
        <p>
          <b>页面没有打开</b>
          <span>可能刚升级过，或网络断开。</span>
        </p>
        <button type="button" className="btn" onClick={() => window.location.reload()}>
          重新加载
        </button>
      </div>
    );
  }
}
