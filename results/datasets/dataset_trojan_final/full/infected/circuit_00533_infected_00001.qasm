OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[6];
cx q[3],q[0];
cx q[1],q[0];
x q[4];
mcphase(pi/4) q[5],q[2];
x q[2];
cx q[5],q[0];
cx q[2],q[0];
cx q[4],q[0];
